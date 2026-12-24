# Operator release checklist

- [ ] Confirm original code rights and Apache-2.0 approval, notices and README accuracy.
- [ ] Inspect the Git tree, all reachable history and local secret-scan results. Only approved release files belong in the transfer.
- [ ] Review clean Ubuntu CPU results, scope of optional probes and outstanding CUDA validation.
- [ ] Confirm Open WebUI identity, branding, credits and third-party notices remain intact.
- [ ] Review package, model, image and license manifests before proposing any binary mirror.
- [ ] Agree on support and confidential reporting with the alpha tester.
- [ ] Approve the exact commit and transfer method before pushing the alpha tag or publishing.

An alpha tester can clone an approved local bundle, run the four README commands, sign in using the fresh local owner account, and run the synthetic fee example. Return only sanitized reproducible observations. Keep production histories, user data and logs on their originating machine.

Verify the packaged commit in a fresh clone of the candidate bundle. From that clone, run the following before transferring the bundle or source archive. The checker compares the root-relative tar contents with the Git tree, checks the attribution manifest, and verifies the original license and notice digests. It also catches files omitted by Git archive export rules.

```sh
git archive --format=tar -o ../leviathan-source.tar HEAD
python3 -IB tests/check_release_attribution.py ../leviathan-source.tar
```
