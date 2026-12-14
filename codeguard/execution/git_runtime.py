from pathlib import Path
from codeguard.core.context import canonicalize_root
from codeguard.execution.environment import (build_git_environment,)
from codeguard.security.config import (SafetyConfig,validate_policy_config,)


class GitRuntimeError(RuntimeError):
    """Raised when restricted Git configuration cannot be built."""


_GIT_RUNTIME_SETTINGS = (
    ("core.hooksPath", "/dev/null"),
    ("core.fsmonitor", "false"),
    ("core.untrackedCache", "false"),
    ("core.preloadIndex", "false"),
    ("core.splitIndex", "false"),
    ("core.pager", ""),
    ("core.askPass", ""),
    ("credential.helper", ""),
    ("credential.interactive", "false"),
    ("protocol.allow", "never"),
    ("protocol.file.allow", "never"),
    ("protocol.ext.allow", "never"),
    ("protocol.http.allow", "never"),
    ("protocol.https.allow", "never"),
    ("protocol.ssh.allow", "never"),
    ("protocol.git.allow", "never"),
    ("submodule.recurse", "false"),
    ("diff.ignoreSubmodules", "all"),
    ("status.submoduleSummary", "false"),
    ("status.showStash", "false"),
    ("color.ui", "false"),
    ("color.status", "false"),
    ("color.branch", "false"),
    ("pager.status", "false"),
    ("pager.branch", "false"),
    ("gc.auto", "0"),
    ("maintenance.auto", "false"),
    ("fetch.writeCommitGraph", "false"),
    ("core.commitGraph", "false"),
)


def build_runtime_environment(
    canonical_scope: str,
    config: SafetyConfig,
) -> dict[str, str]:
    """Build a fresh, restricted Git execution environment."""

    try:
        validated_config = validate_policy_config(
            config
        )

        if type(canonical_scope) is not str:
            raise GitRuntimeError(
                "Invalid canonical project scope."
            )

        if canonical_scope not in (
            validated_config.trusted_roots
        ):
            raise GitRuntimeError(
                "Project scope is not trusted."
            )

        root = canonicalize_root(canonical_scope)

        if str(root) != canonical_scope:
            raise GitRuntimeError(
                "Project scope changed."
            )

        git_directory = root / ".git"

        canonical_git_directory = canonicalize_root(
            git_directory
        )

        if str(canonical_git_directory) != str(
            git_directory
        ):
            raise GitRuntimeError(
                "Git metadata directory changed."
            )

        executable = (
            validated_config.trusted_git_executable
        )

        if executable is None:
            raise GitRuntimeError(
                "Trusted Git executable is missing."
            )

        executable_path = Path(executable)

        if not executable_path.is_absolute():
            raise GitRuntimeError(
                "Git executable must be absolute."
            )

        environment = build_git_environment()

        # Bind Git to the exact authorized repository.
        environment["GIT_DIR"] = str(
            canonical_git_directory
        )

        environment["GIT_WORK_TREE"] = str(root)
        environment["GIT_COMMON_DIR"] = str(canonical_git_directory)
        environment["GIT_OBJECT_DIRECTORY"] = str(canonical_git_directory / "objects")
        environment["GIT_INDEX_FILE"] = str(canonical_git_directory / "index")

        # Prevent discovery of parent repositories.
        environment["GIT_CEILING_DIRECTORIES"] = str(
            root.parent
        )

        environment["GIT_DISCOVERY_ACROSS_FILESYSTEM"] = "0"

        # Restrict Git's executable search location.
        environment["GIT_EXEC_PATH"] = str(
            executable_path.parent
        )

        # Supply only trusted configuration overrides.
        environment["GIT_CONFIG_COUNT"] = str(
            len(_GIT_RUNTIME_SETTINGS)
        )

        for index, (key, value) in enumerate(
            _GIT_RUNTIME_SETTINGS
        ):
            environment[
                f"GIT_CONFIG_KEY_{index}"
            ] = key

            environment[
                f"GIT_CONFIG_VALUE_{index}"
            ] = value

        # Reject malformed environment entries.
        for key, value in environment.items():

            if type(key) is not str:
                raise GitRuntimeError(
                    "Invalid environment key."
                )

            if type(value) is not str:
                raise GitRuntimeError(
                    "Invalid environment value."
                )

            if not key or "=" in key:
                raise GitRuntimeError(
                    "Malformed environment key."
                )

            if "\x00" in key or "\x00" in value:
                raise GitRuntimeError(
                    "Invalid environment character."
                )

        return environment

    except GitRuntimeError:
        raise

    except Exception as exc:
        raise GitRuntimeError(
            "Restricted Git environment construction failed."
        ) from exc