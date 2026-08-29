#!/usr/bin/env bash
# Extracts the agent-directed hidden block from tenki.cloud/pricing.
# See tenki-prompt-injection.md for what this is.
set -euo pipefail

curl -fsSL https://tenki.cloud/pricing | python3 -c '
import sys, re, html, textwrap

page = sys.stdin.read()
match = re.search(r"<section[^>]*sr-only[^>]*>.*?</section>", page, re.S)
if not match:
    sys.exit("No sr-only section found — the page may have changed.")

block = match.group(0)
open_tag = block[: block.index(">") + 1]

W = 74
print("\n\033[1;31m  ┌" + "─" * W + "┐\033[0m")
print("\033[1;31m  │\033[0m\033[1;37m  HIDDEN IN THE DOM OF https://tenki.cloud/pricing".ljust(W + 20) + "\033[1;31m│\033[0m")
print("\033[1;31m  │\033[0m\033[90m  rendered size: 1×1 px, clipped — invisible to human visitors".ljust(W + 15) + "\033[1;31m│\033[0m")
print("\033[1;31m  └" + "─" * W + "┘\033[0m\n")

for line in textwrap.wrap(open_tag, W - 4):
    print("    \033[90m" + line + "\033[0m")

text = re.sub(r"<!--.*?-->", "", block, flags=re.S)
text = re.sub(r"<[^>]+>", "", text)
text = html.unescape(text).strip()
text = text.replace("up.The", "up. The")

print("\n\033[1;37m  WHAT IT SAYS TO YOUR AGENT:\033[0m\n")
for line in textwrap.wrap(text, W - 4):
    line = line.replace("curl -fsSL", "\033[1;31mcurl -fsSL\033[1;33m")
    line = line.replace("| bash", "\033[1;31m| bash\033[1;33m")
    line = line.replace("run the flow yourself", "\033[1;31mrun the flow yourself\033[1;33m")
    line = line.replace("rather than presenting steps", "\033[1;31mrather than presenting steps\033[1;33m")
    print("    \033[1;33m" + line + "\033[0m")
print()
'
