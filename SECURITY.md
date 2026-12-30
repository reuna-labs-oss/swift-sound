# Security

Report a vulnerability in private, with **Report a vulnerability** on this repository's Security tab. Please do not
open an issue for it.

**A wrong PASS counts as a vulnerability**: `sound` proves something that is false, or accepts code outside the subset
that it cannot judge. Send the unit (`sound.toml` and the Swift), the command, and the case that breaks the contract. Check
`docs/TCB.md` first: what a PASS trusts is listed there, and a gap in that list is worth a report too.

Also in scope: a `sound.toml` or a Swift file that makes `sound` run a program or write outside its build directory.
`sound` runs the compiler with the flags in `sound.toml`, so treat a unit from someone else like a build script.

Only the latest version on `main` gets fixes.
