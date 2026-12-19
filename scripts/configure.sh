#!/usr/bin/env bash
source "$(dirname "$0")/env.sh"
test -x "$LLAMA"
# Match the deployed profile but point it at the checked, local model files.
sed -e '/^model:$/,/^residency:/{ /^model:$/c\model: thinker
/^residency:/!d
}' -e "s|/home/me/drafters/|$R/models/thinker/|g" \
 "$R/config/recipes/llamacpp/fish-realtime1-mini-thinker-gb10/deployment-mtp-q4-k1.yaml" > "$R/config/thinker.yaml"
capyctl validate config --file "$R/config/thinker.yaml"
if ! capyctl engine list 2>/dev/null | grep -q llamacpp-mtp; then
  capyctl engine add "$LLAMA" --name llamacpp-mtp --approve-option=--spec-draft-model --approve-path "$R/models/thinker"
fi
