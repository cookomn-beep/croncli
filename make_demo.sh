#!/bin/sh
# Records demo.txt by actually running the CLI. Run from the repository root:
#   sh make_demo.sh > demo.txt
run() {
    printf '$ %s\n' "$*"
    sh -c "$*" 2>&1
    printf '[exit %s]\n\n' "$?"
}
run "python3 -m croncli '*/15 9-17 * * MON-FRI' --from '2026-12-19 02:20' -n 5"
run "python3 -m croncli '0 0 1,15 * 5' --from '2026-12-19 00:00' -n 8"
run "python3 -m croncli --explain '*/15 9-17 * * MON-FRI'"
run "python3 -m croncli --explain '30 4 1,15 * 5'"
run "python3 -m croncli --explain @weekly"
run "python3 -m croncli --validate '0 0 29 2 *' --from '2027-01-01 00:00'"
run "python3 -m croncli '30 2 * * *' --from '2026-03-07 00:00' --tz America/New_York -n 3"
run "python3 -m croncli '30 1 * * *' --from '2026-10-31 00:00' --tz America/New_York -n 4"
run "python3 -m croncli '0 0 29 2 *' --from '2096-03-01 00:00' -n 2"
run "python3 -m croncli '0 9 * * *' --from '2026-12-19T00:00:00Z' --tz Asia/Shanghai -n 2"
run "python3 -m croncli ''"
run "python3 -m croncli '5-1 * * * *'"
run "python3 -m croncli '*/0 * * * *'"
run "python3 -m croncli '0 0 30 2 *' --from '2026-01-01 00:00'"
run "python3 -m croncli '* * * * *' --tz Mars/Base"
run "python3 -m croncli '* * * * *' --from yesterday"
run "python3 -m croncli '* * * * *' -n 0"
run "python3 -m croncli '* * * * *' --from '2026-03-08 02:30' --tz America/New_York"
