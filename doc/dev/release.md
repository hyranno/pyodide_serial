# Releasing

A version tag (`v0.1.0`) on `main` makes `.github/workflows/release.yml` run all checks of the CI and publish to
[PyPI](https://pypi.org/project/pyodide-serial/) with [Trusted Publishing](https://docs.pypi.org/trusted-publishers/),
so there is no API token. The demo site is published separately, by hand (`.github/workflows/pages.yml`).

A version on PyPI cannot be replaced, only yanked: a mistake needs a new version.

## Setup (once)

1. PyPI, *Your account → Publishing*: add a pending publisher for GitHub with these values. The project itself is
   created by the first release. The name is not reserved until then.

   | Field | Value |
   |---|---|
   | PyPI project name | `pyodide-serial` |
   | Owner | `hyranno` |
   | Repository name | `pyodide_serial` |
   | Workflow name | `release.yml` |
   | Environment name | `pypi` |

2. GitHub, *Settings → Environments*: create `pypi`. Under *Deployment branches and tags*, allow only tags `v*`,
   and add yourself under *Required reviewers*: the release then waits for your approval before it is published.
3. GitHub, *Settings → Pages*: set *Source* to *GitHub Actions*.

## Each release

1. Check with real ports: `board-checks.ipynb` (see [testing.md](testing.md)), if the package changed since the last
   time.
2. In a pull request, set the version:
   - `__version__` in `src/pyodide_serial/__init__.py`
   - the wheel's name in `site/jupyter-lite.json` and `site/jupyter_lite_config.json`; the unit tests fail if it differs
   - `CHANGELOG.md`: rename *Unreleased* to the version with the date, and add an empty *Unreleased* above it
3. After merging it, tag the merge commit:

   ```sh
   git switch main && git pull
   git tag v0.1.0
   git push origin v0.1.0
   ```

4. Approve the deployment to `pypi` on the page of the workflow run.
5. Publish the demo site from `main`: *Actions → Demo site → Run workflow*, or `gh workflow run pages.yml`.
   Open <https://hyranno.github.io/pyodide_serial/notebooks/index.html?path=demo.ipynb> and run the notebook.

The demo shares its origin, and so the permissions for serial ports, with all other pages under `hyranno.github.io`
(see "Before you publish" in [device-sites.md](../device-sites.md)). This is accepted for a demo, to avoid a domain or
an organization only for it; `demo.ipynb`, `usbtmc.ipynb` and `device-check.ipynb` warn their users. Keep these warnings as
long as the origin is shared.
