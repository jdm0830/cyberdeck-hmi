#!/bin/sh
# BOLD vs NORMAL color test. The bold PIN pad rendered gold; normal-weight blocks
# only render one teal index. Does bold (\e[1m) unlock a real color range?
e=$(printf '\033')
b="XXXXXXXXXX"

draw() {
  printf '%s[2J%s[H' "$e" "$e"
  printf 'BOLD vs NORMAL -- which lines have COLOR?\n\n'
  printf '1 norm grn46 %s[38;5;46m%s%s[0m\n'     "$e" "$b" "$e"
  printf '2 BOLD grn46 %s[1;38;5;46m%s%s[0m\n'   "$e" "$b" "$e"
  printf '3 norm grn40 %s[38;5;40m%s%s[0m\n'     "$e" "$b" "$e"
  printf '4 BOLD grn40 %s[1;38;5;40m%s%s[0m\n'   "$e" "$b" "$e"
  printf '5 BOLD grn34 %s[1;38;5;34m%s%s[0m\n'   "$e" "$b" "$e"
  printf '6 BOLD gold  %s[1;38;5;214m%s%s[0m\n'  "$e" "$b" "$e"
  printf '7 BOLD ansiG %s[1;32m%s%s[0m\n'        "$e" "$b" "$e"
  printf '8 BOLD red   %s[1;38;5;196m%s%s[0m\n'  "$e" "$b" "$e"
  printf '\nWhich numbers show COLOR, and what colors?\n'
}

i=0
while [ "$i" -lt 60 ]; do
  draw
  i=$((i + 1))
  sleep 15
done
