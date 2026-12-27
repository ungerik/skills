## Testing

Run `tests/run.py` from the repository root for the full Python unittest suite.
To run one file, use `tests/run.py tests/test_checks.py`. The Go tests need Go.

## After a release

Every time a new version of the skills is released, install it on the
development machine in the same run, without asking. Start once the GitHub
release is published:

```sh
claude plugin marketplace update ungerik && claude plugin update ship-request@ungerik
codex plugin marketplace upgrade ungerik && codex plugin add ship-request@ungerik
agy plugin install https://github.com/ungerik/skills
grok plugin marketplace update ungerik && grok plugin update ship-request
```

Skip agents that are not installed. If an agent does not have the plugin yet,
use its install command from `README.md`. Don't add copies with `npx skills` or
`gh skill`: the skills would appear twice.

Then compare the installed version with `VERSION`, using `claude plugin list`,
`codex plugin list`, `agy plugin list` and the output of `grok plugin update`.
Report the version of each agent and every update that failed. Running sessions
keep the old version until restarted.
