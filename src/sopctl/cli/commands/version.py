"""``sopctl version`` — image, tool and recipe versions (T031; US1 AS1).

The command renders :func:`sopctl.core.ops.version`: the image version, every
pinned tool and the pinned Soperator recipe version and commit, all from the
single ``versions.json`` the image ships. It works without a workspace,
without a repository checkout and without a network (quickstart scenario 1).
"""

from __future__ import annotations

import typer

from sopctl.core import ops
from sopctl.core.ops import OpContext


def register(app: typer.Typer) -> None:
    @app.command("version", help="Report the image, tool and recipe versions pinned in this build.")
    def version_command(ctx: typer.Context) -> None:
        """One-shot command: no workspace, no project, no sink."""
        state = ctx.obj
        renderer = state.renderer() if state is not None else None
        info = ops.version(OpContext())

        if renderer is not None and renderer.options.json:
            renderer.finish("version", True, result=info)
            return

        if renderer is None:  # pragma: no cover — the callback always sets obj
            from sopctl.cli.render import Renderer

            renderer = Renderer()

        recipe = info.recipe
        renderer.print(f"sopctl image {info.image}")
        renderer.print(f"recipe {recipe.version}-{recipe.subversion} ({recipe.commit[:8]})")
        renderer.print("tools:")
        for name, pinned in sorted(info.tools.items()):
            renderer.print(f"  {name} {pinned}")
