# Workspace example

From the repository root, run `python3 -B -m unittest discover -s examples/fee -v`. The two tests cover both endpoints and four rejected values. For a disposable Developer task, copy the fee directory into your installation's phase10/workspace directory. Open Leviathan Developer and begin the message with `Project: fee` on a separate line. Ask it to inspect the contract, run the tests and deliver a source file. Use the saved Workspace record to check the actual exit status, current verification and delivery receipts. Generated source alone is insufficient evidence.

The [shipping-fee lab](../docs/reverse-engineering.md) includes a C program for native inspection and an independent Python test for its command-line behavior. Compile outside the release tree so generated executables stay outside the sealed source inventory.
