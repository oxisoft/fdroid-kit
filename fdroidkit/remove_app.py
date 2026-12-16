"""`fdroidkit remove-app`: retire an app from the repo cleanly.

An app leaves a repo when it is discontinued, moved to F-Droid main, or renamed to a new
package. Deleting its files by hand is easy to get half right: a leftover APK keeps it in the
index, a leftover pin or badge keeps it in the config, and a careless `fdroid update` on a tree
that lost some other app's APK drops that app too. `remove-app` does it in one step:

  1. refuse an unknown package; check every other published app still has its APK
  2. delete metadata/<pkg>.yml, metadata/<pkg>/ (listings), the app's APKs (and their
     signatures) in repo/ and, unless --keep-archive, archive/, the per-app graphics fdroid
     wrote to repo/<pkg>/, and the app's entries in fdroidkit.json (apps.<pkg>, site.badges)
     --dry-run lists all of it and stops
  3. the `refresh` flow: `fdroid update`, --after-update hooks, `fdroid deploy`, --rsync-site
  4. read back: the live index carries the new timestamp AND no longer lists the package; the
     local landing page (site/) and the live one (site.site_url) no longer show it

The signer pins live in metadata/<pkg>.yml (AllowedAPKSigningKeys), so they go with it.
Installed copies stay on users' phones; they just get no more updates from this repo.
"""
from __future__ import annotations

import json
import re
import shutil
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import keyguard
from .publish import PublishError, find_fdroid, log, metadata_path, missing_env, run
from .refresh import RefreshOptions, _live, readback, refresh, unbacked_apps

_PKG_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$")


@dataclass
class RemoveOptions:
    repo: Path
    package: str
    keep_archive: bool = False
    dry_run: bool = False
    fdroid: str | None = None
    live_url: str | None = None
    after_update: list[str] = field(default_factory=list)
    rsync_site: str | None = None
    readback: bool = True
    deploy: bool = True
    readback_attempts: int = 6
    readback_delay: float = 5.0
    allow_key_in_tree: bool = False


@dataclass
class Plan:
    files: list[Path] = field(default_factory=list)   # files and directories to delete
    config: list[str] = field(default_factory=list)   # "fdroidkit.json: apps.<pkg>" etc.

    def lines(self, repo: Path) -> list[str]:
        out = []
        for p in self.files:
            rel = p.relative_to(repo)
            out.append(f"delete {rel}{'/' if p.is_dir() else ''}")
        out += [f"edit {c}" for c in self.config]
        return out


def _app_files(d: Path, pkg: str) -> list[Path]:
    """<pkg>_<versionCode>.apk and what fdroid keeps next to it (.asc, .idsig, _src.tar.gz),
    never another package that merely shares the prefix (com.example.app_pro)."""
    if not d.is_dir():
        return []
    rx = re.compile(re.escape(pkg) + r"_\d+(\.|_src)")
    out = [p for p in d.iterdir() if p.is_file() and rx.match(p.name)]
    # launcher icons `fdroid update` extracts: icons/, icons-120/ ... as <pkg>.<versionCode>.png
    irx = re.compile(re.escape(pkg) + r"\.\d+\.png$")
    for icons in d.glob("icons*"):
        if icons.is_dir():
            out += [p for p in icons.iterdir() if p.is_file() and irx.match(p.name)]
    return sorted(out)


def _badges_file(repo: Path, cfg: dict) -> Path | None:
    b = cfg.get("site", {}).get("badges")
    return repo / b if isinstance(b, str) else None


def plan(repo: Path, pkg: str, keep_archive: bool = False) -> Plan:
    pl = Plan()
    meta = metadata_path(repo, pkg)
    for p in (meta, repo / "metadata" / pkg):
        if p.exists():
            pl.files.append(p)
    pl.files += _app_files(repo / "repo", pkg)
    if (repo / "repo" / pkg).is_dir():
        pl.files.append(repo / "repo" / pkg)
    if not keep_archive:
        pl.files += _app_files(repo / "archive", pkg)
        if (repo / "archive" / pkg).is_dir():
            pl.files.append(repo / "archive" / pkg)
    # app icons `fdroidkit site` copied next to the landing page (site/appicons/, per locale too)
    if (repo / "site").is_dir():
        pl.files += sorted(p for p in (repo / "site").rglob(f"appicons/{pkg}.png") if p.is_file())
    kit = repo / "fdroidkit.json"
    if kit.exists():
        try:
            cfg = json.loads(kit.read_text())
        except json.JSONDecodeError as e:
            raise PublishError(f"{kit}: {e}") from e
        if pkg in cfg.get("apps", {}):
            pl.config.append(f"fdroidkit.json: apps.{pkg}")
        badges = cfg.get("site", {}).get("badges")
        if isinstance(badges, dict) and pkg in badges:
            pl.config.append(f"fdroidkit.json: site.badges.{pkg}")
        bf = _badges_file(repo, cfg)
        if bf and bf.exists():
            try:
                if pkg in json.loads(bf.read_text()):
                    pl.config.append(f"{bf.relative_to(repo)}: {pkg}")
            except json.JSONDecodeError as e:
                raise PublishError(f"{bf}: {e}") from e
    return pl


def _write_json(p: Path, data) -> None:
    p.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def apply(repo: Path, pkg: str, pl: Plan) -> None:
    for p in pl.files:
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()
    if not pl.config:
        return
    kit = repo / "fdroidkit.json"
    cfg = json.loads(kit.read_text())
    changed = False
    if pkg in cfg.get("apps", {}):
        del cfg["apps"][pkg]
        changed = True
    badges = cfg.get("site", {}).get("badges")
    if isinstance(badges, dict) and pkg in badges:
        del badges[pkg]
        changed = True
    if changed:
        _write_json(kit, cfg)
    bf = _badges_file(repo, cfg)
    if bf and bf.exists():
        data = json.loads(bf.read_text())
        if pkg in data:
            del data[pkg]
            _write_json(bf, data)


def _shown(html: str, pkg: str) -> bool:
    """The page still offers the app: its row (data-app) or an Obtainium/add link with its id."""
    return (f'data-app="{pkg}"' in html
            or re.search(r"appId=" + re.escape(pkg) + r"(?![\w.])", html) is not None)


def local_site_hits(repo: Path, pkg: str) -> list[str]:
    site = repo / "site"
    if not site.is_dir():
        return []
    return sorted(str(p.relative_to(repo)) for p in site.rglob("*.html") if _shown(p.read_text(errors="replace"), pkg))


def _site_url(repo: Path) -> str:
    try:
        return (json.loads((repo / "fdroidkit.json").read_text()).get("site", {}).get("site_url") or "").rstrip("/")
    except (OSError, ValueError):
        return ""


def assert_gone(live_url: str, pkg: str, site_url: str = "", opener: Callable = urllib.request.urlopen) -> None:
    req = urllib.request.Request(f"{live_url}/index-v2.json", headers={"Cache-Control": "no-cache"})
    with opener(req, timeout=30) as r:
        idx = json.load(r)
    if pkg in idx.get("packages", {}):
        raise PublishError(f"read-back failed: the live index still lists {pkg}")
    log(f"live index no longer lists {pkg}")
    if site_url:
        req = urllib.request.Request(site_url + "/", headers={"Cache-Control": "no-cache"})
        try:
            with opener(req, timeout=30) as r:
                html = r.read().decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001  (the page may live elsewhere or deploy later)
            log(f"warning: landing page {site_url}/ not read ({e}); check it shows no {pkg}")
            return
        if _shown(html, pkg):
            raise PublishError(f"read-back failed: the landing page {site_url}/ still shows {pkg} "
                               "(render it with --after-update \"fdroidkit site\" and ship it with --rsync-site)")
        log(f"landing page {site_url}/ no longer shows {pkg}")


def remove_app(opts: RemoveOptions, runner: Callable = run, sleep: Callable = time.sleep) -> int:
    repo = opts.repo.resolve()
    pkg = opts.package
    if not _PKG_RE.match(pkg):
        raise PublishError(f"not an application id: {pkg!r}")
    if not (repo / "metadata").is_dir():
        raise PublishError(f"no metadata/ in {repo} (is --repo the F-Droid working tree?)")
    pl = plan(repo, pkg, opts.keep_archive)
    if not metadata_path(repo, pkg).exists() and not pl.files:
        raise PublishError(f"unknown package {pkg}: no metadata/{pkg}.yml and no APK in repo/ or archive/")
    others = [m for m in unbacked_apps(repo) if not m.startswith(pkg + " ")]
    if others:
        raise PublishError("refusing to remove: no APK in repo/ or archive/ for " + ", ".join(others)
                           + "; the re-index would drop them too (run `fdroidkit restore` first)")
    for line in pl.lines(repo):
        log(("would " if opts.dry_run else "") + line)
    if opts.keep_archive:
        kept = _app_files(repo / "archive", pkg)
        if kept:
            log(f"keeping {len(kept)} file(s) in archive/ (--keep-archive)")
    if opts.dry_run:
        log(f"dry run: nothing deleted, rebuilt or deployed ({len(pl.files)} path(s), {len(pl.config)} config edit(s))")
        return 0
    # every check refresh would make, BEFORE anything is deleted
    keyguard.guard(repo, opts.allow_key_in_tree)
    find_fdroid(opts.fdroid)
    unset = missing_env(repo)
    if unset:
        raise PublishError("config.yml reads from unset environment variables: " + ", ".join(unset))
    live_url = _live(repo, opts.live_url)
    if opts.readback and not live_url:
        raise PublishError("no live URL: set repo_url in config.yml, pass --live-url, or --no-readback")
    apply(repo, pkg, pl)
    log(f"removed {pkg} locally ({len(pl.files)} path(s), {len(pl.config)} config edit(s))")
    r = RefreshOptions(repo=repo, fdroid=opts.fdroid, live_url=opts.live_url, after_update=opts.after_update,
                       rsync_site=opts.rsync_site, readback=False, deploy=opts.deploy,
                       allow_key_in_tree=opts.allow_key_in_tree,
                       readback_attempts=opts.readback_attempts, readback_delay=opts.readback_delay)
    refresh(r, runner=runner, sleep=sleep)
    idx = repo / "repo" / "index-v2.json"
    if idx.exists() and pkg in json.loads(idx.read_text()).get("packages", {}):
        raise PublishError(f"the new local index still lists {pkg}: an APK of it is left in repo/")
    hits = local_site_hits(repo, pkg)
    if hits:
        raise PublishError(f"the landing page still shows {pkg}: {', '.join(hits)} (re-render it with "
                           "--after-update \"fdroidkit site\")")
    if opts.readback:
        from .refresh import local_timestamp
        readback(r, live_url, local_timestamp(repo), sleep)
        assert_gone(live_url, pkg, _site_url(repo))
        log(f"F-Droid: {pkg} removed from the live repo")
    else:
        log(f"{pkg} removed from the local index; read-back skipped")
    return 0
