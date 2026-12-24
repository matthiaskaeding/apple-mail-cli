#!/bin/sh
# Symlink mailread, maildraft, and their agent skills into $HOME.
set -eu

repo="$(cd "$(dirname "$0")" && pwd)"

link() {
    src="$repo/$1"
    dst="$HOME/$2"
    if [ -L "$dst" ]; then
        ln -sfn "$src" "$dst"
    elif [ -e "$dst" ]; then
        echo "skip: $dst is a regular file. Compare it with $src, then remove it." >&2
        return 0
    else
        mkdir -p "$(dirname "$dst")"
        ln -s "$src" "$dst"
    fi
    echo "ok:   $dst -> $src"
}

link mailread/mailread  ".local/bin/mailread"
link maildraft/maildraft ".local/bin/maildraft"

link mailread/skill  ".agents/skills/mailread"
link mailread/skill  ".claude/skills/mailread"
link mailread/skill  ".gemini/config/skills/mailread"

link maildraft/skill ".agents/skills/maildraft"
link maildraft/skill ".claude/skills/maildraft"
link maildraft/skill ".gemini/config/skills/maildraft"
