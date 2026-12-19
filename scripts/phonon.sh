#!/usr/bin/env bash
# English speech. Accept Gradium's model terms on Hugging Face first.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
model=.runtime/models/phonon-native-13.3m-en
catalog=.runtime/models/phonon-catalog
hf download gradium/phonon-13.3m-en --revision 69ad221909af44d07c33103d381fa853b632d3d7 \
  --local-dir "$model" README.md config.json tokenizer.json model.q8.gguf default-voice.safetensors
hf download gradium/phonon-voices --revision 48cc4f312168a83651a71485b58640f09ad4bc36 \
  --local-dir "$catalog" README.md voices.jsonl \
  voices/Bla6SbVMczYnOhfK.safetensors voices/4rdlkbxRv4m3UQTW.safetensors
cd .runtime/models
sha256sum -c - <<'CHECKSUMS'
1f40ced22dfee63a825b9a73b9c0c6bdd0c65088a1457383e662f860e6ee3698  phonon-native-13.3m-en/config.json
6f96d721c7f5c279af1cc91e986015b67d65b92048dd508d2a441c3b564f2f0f  phonon-native-13.3m-en/tokenizer.json
76451f2ac8c4657c77ecb6001ac8679e36fb1c3b443081edda525a59c9be0923  phonon-native-13.3m-en/model.q8.gguf
6b3da6e2d796a20c51af892c482bd6509fb88267a221aff83c870843dee2a123  phonon-native-13.3m-en/default-voice.safetensors
f739e8c4c76ee7f92e7c94a82002748c8cd22e99582ac49f7b9b94cd63786e18  phonon-catalog/voices/Bla6SbVMczYnOhfK.safetensors
1825368996affd46d115dc77a8e3b0b07dbc375e86109f8e3db44897d842c079  phonon-catalog/voices/4rdlkbxRv4m3UQTW.safetensors
CHECKSUMS
