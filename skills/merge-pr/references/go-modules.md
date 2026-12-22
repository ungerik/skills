# Tags for Go modules

Go finds the version of a submodule only through a tag that starts with the submodule's folder. Tagging only `v1.2.4` would release the root module and leave the submodules behind.

```sh
prw go tags --version v1.2.4 [--include <folder confirmed as released>]
```

Use the `tag` from `prw version`.

1. `questions` is not empty: it is unclear whether a module is released. Ask. Modules that only pin tools are in `skipped` and get no tag.
2. `problems` is not empty: stop and explain. From `v2` on, Go requires every module path to end in `/v2`.
3. Every module gets the same version as the root module, whether or not it changed.
4. Check that none of the tags exists yet, locally (`localCommit`) or on GitHub (`git ls-remote --tags origin`). A tag that exists on the right commit is done. One on another commit: stop and show both. Never move a tag.
5. Create the missing tags on the merged commit, and push them in one step, so that either all arrive or none:

   ```sh
   git tag v1.2.4 <merged commit> && git tag utils/v1.2.4 <merged commit>
   git push --atomic origin refs/tags/v1.2.4 refs/tags/utils/v1.2.4
   ```

   Use annotated or signed tags if the repository's existing tags are.
6. Read back every tag from GitHub with `git ls-remote` and compare its commit.
7. Create one GitHub release, for the root tag.

Leave local `replace` lines and the placeholder version `v0.0.0-00010101000000-000000000000` in submodules as they are. They are intended.

GitHub starts no tag-triggered workflows when more than three tags are pushed at once. If `moreThanThree` is true and the repository has such a workflow, say so in the report.
