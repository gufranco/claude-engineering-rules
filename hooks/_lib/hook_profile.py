from __future__ import annotations

import os

MINIMAL_HOOKS = frozenset(
    {
        "dangerous-command-blocker",
        "env-file-guard",
        "secret-scanner",
        "machine-leak-guard",
        "hardware-action-guard",
        "release-surface-guard",
        "release-surface-guard",
        "sandbox-link-guard",
        "sandbox-link-audit",
        "worktree-location-guard",
        "git-author-guard",
        "aws-profile-guard",
        "gcloud-config-guard",
        "kubectl-context-guard",
        "docker-context-guard",
        "terraform-workspace-guard",
        "mise-global-guard",
        "settings-hygiene",
        "internal-config-leakage",
        "ai-attribution-blocker",
        "ai-process-leak-blocker",
        "large-file-blocker",
        "symlink-commit-blocker",
        "staged-scope-guard",
        "user-supplied-artifact-guard",
        "english-only-reminder",
        "config-protection",
        "pr-merge-blocker",
        "pr-comment-discipline",
    }
)

STANDARD_HOOKS = MINIMAL_HOOKS | frozenset(
    {
        "ai-review-request",
        "banned-phrases-blocker",
        "banned-prose-chars",
        "ai-slop-blocker",
        "normative-keyword-discipline",
        "console-log-blocker",
        "comment-blocker",
        "test-aaa-markers",
        "as-any-blocker",
        "mock-internal-blocker",
        "todo-marker-blocker",
        "found-fix-rationalization-blocker",
        "mutation-method-blocker",
        "python-mutation-guard",
        "polyglot-immutability-guard",
        "idempotency-guard",
        "immutability-analyzers",
        "redis-atomicity",
        "check-then-act-blocker",
        "transaction-scope-guard",
        "dedup-store-guard",
        "test-isolation-guard",
        "ci-rerun-guard",
        "test-isolation-push-gate",
        "concurrent-fanout-guard",
        "drizzle-raw-sql-blocker",
        "drizzle-schema-sync",
        "prisma-raw-sql-blocker",
        "prisma-schema-sync",
        "sequelize-raw-sql-blocker",
        "sequelize-schema-sync",
        "typeorm-raw-sql-blocker",
        "typeorm-schema-sync",
        "migration-idempotency",
        "dockerfile-compose-quality",
        "docker-ephemeral-guard",
        "host-health-check",
        "temp-sweeper",
        "hardware-session-context",
        "markdown-link-discipline",
        "doc-sync-guard",
        "conventional-commits",
        "commit-test-weakening",
        "background-exit-status",
        "smart-formatter",
        "edit-accumulator",
        "stop-format-typecheck",
        "compact-context-saver",
        "vault-capture-queue",
        "notify-webhook",
        "bulk-resolve-blocker",
        "force-push-during-review",
        "gh-token-guard",
        "glab-token-guard",
        "retro-pointer",
        "review-state-guard",
        "rtk-rewrite",
        "subagent-brief-quality",
        "mcp-health-check",
        "workflow-guard",
        "package-manager-guard",
        "foreign-session-guard",
    }
)

STRICT_HOOKS = STANDARD_HOOKS | frozenset(
    {
        "gateguard-fact-force",
    }
)

PROFILES = {
    "minimal": MINIMAL_HOOKS,
    "standard": STANDARD_HOOKS,
    "strict": STRICT_HOOKS,
}


def _csv_set(env_var: str) -> frozenset[str]:
    value = os.environ.get(env_var, "")
    if not value:
        return frozenset()
    return frozenset(token.strip() for token in value.split(",") if token.strip())


def should_run(hook_id: str) -> bool:
    profile = os.environ.get("CLAUDE_HOOK_PROFILE", "standard").lower()
    if profile not in PROFILES:
        return True

    enabled = _csv_set("CLAUDE_ENABLED_HOOKS")
    disabled = _csv_set("CLAUDE_DISABLED_HOOKS")

    if hook_id in disabled:
        return False
    if hook_id in enabled:
        return True
    return hook_id in PROFILES[profile]
