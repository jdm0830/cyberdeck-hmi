#!/usr/bin/env bash
# CyberDeckOS — Parallel Agent Worktree Manager
# Usage: ./scripts/batch-agents.sh wave-start w2-a config-theme
#
# Creates isolated git worktrees for each parallel subagent,
# launches them via opencode, and collects results back to main.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORKTREE_BASE="/tmp/cyberdeckos-agents"

usage() {
    cat <<'EOF'
Usage: batch-agents.sh <command> [args]

Commands:
    create <branch-prefix> <count>
        Create N worktrees from main (e.g., create w2 6)
        Branches: w2-1, w2-2, ..., w2-N

    list
        Show all active worktrees

    collect <branch-prefix>
        Merge completed worktrees into main
        Each worktree must be committed on its branch.

    clean <branch-prefix>
        Remove worktrees and their branches

    status <branch-prefix>
        Show git status for each worktree

Example:
    ./scripts/batch-agents.sh create w2 6
    # ... launch agents in each worktree ...
    ./scripts/batch-agents.sh collect w2
    ./scripts/batch-agents.sh clean w2
EOF
}

create_worktrees() {
    local prefix="${1:?usage: create <prefix> <count>}"
    local count="${2:?usage: create <prefix> <count>}"

    mkdir -p "$WORKTREE_BASE"
    cd "$REPO_ROOT"

    for i in $(seq 1 "$count"); do
        local branch="${prefix}-${i}"
        local dir="${WORKTREE_BASE}/${branch}"

        if [ -d "$dir" ]; then
            echo "WARN: $dir already exists, skipping"
            continue
        fi

        echo "=> Creating worktree: $branch -> $dir"
        git branch "$branch" main 2>/dev/null || true
        git worktree add "$dir" "$branch"
    done

    echo ""
    echo "Done. ${count} worktrees created in ${WORKTREE_BASE}/"
}

list_worktrees() {
    cd "$REPO_ROOT"
    echo "=== Git Worktrees ==="
    git worktree list --porcelain | grep -E '^worktree|^branch' | paste - - | column -t -s $'\t'
}

collect_worktrees() {
    local prefix="${1:?usage: collect <prefix>}"
    cd "$REPO_ROOT"

    echo "=> Collecting worktrees for prefix '$prefix'"
    echo "    WARNING: Squash-merging all ${prefix}-* branches into main"
    echo ""

    for branch in $(git branch --list "${prefix}-*" --format '%(refname:short)'); do
        echo "    Merging: $branch"
        git merge --squash "$branch" -m "WIP - ${prefix}: squash merged agent work" || {
            echo "ERROR: merge failed for $branch"
            echo "Resolve manually: git checkout main && git merge --squash $branch"
            exit 1
        }
    done

    git commit -m "WIP - Wave ${prefix}: consolidate parallel agent work" || {
        echo "Nothing to commit (all worktrees empty?)"
    }
}

clean_worktrees() {
    local prefix="${1:?usage: clean <prefix>}"
    cd "$REPO_ROOT"

    for branch in $(git branch --list "${prefix}-*" --format '%(refname:short)'); do
        local dir="${WORKTREE_BASE}/${branch}"
        if [ -d "$dir" ]; then
            echo "=> Removing worktree: $branch"
            git worktree remove "$dir" --force 2>/dev/null || true
            rm -rf "$dir"
        fi
        git branch -D "$branch" 2>/dev/null || true
    done

    echo "Done. ${prefix}-* branches and worktrees cleaned."
}

show_status() {
    local prefix="${1:?usage: status <prefix>}"

    for branch in $(cd "$REPO_ROOT" && git branch --list "${prefix}-*" --format '%(refname:short)'); do
        local dir="${WORKTREE_BASE}/${branch}"
        echo "=== $branch ==="
        if [ -d "$dir" ]; then
            (cd "$dir" && git status --short && git log --oneline -2)
        else
            echo "    (worktree missing)"
        fi
        echo ""
    done
}

CMD="${1:-help}"
case "$CMD" in
    create)   create_worktrees "${2:-}" "${3:-}" ;;
    list)     list_worktrees ;;
    collect)  collect_worktrees "${2:-}" ;;
    clean)    clean_worktrees "${2:-}" ;;
    status)   show_status "${2:-}" ;;
    *)        usage ;;
esac
