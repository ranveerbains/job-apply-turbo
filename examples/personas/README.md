# Example users

Three invented people used by the tests and as worked examples of a finished
setup. Every name, employer and number is made up.

| Folder | Who | Shows |
|---|---|---|
| developer/ | Backend developer in Toronto | tech job boards, remote roles, two resume tracks |
| nurse/ | Registered nurse in Brisbane | registration numbers, selection statements, health boards |
| accountant/ | Management accountant in London | non-tech sources, professional body, sponsorship screening |

Each folder holds a finished setup: `config.yaml`, `facts.md`,
`resume.yaml`, `stories.md`, `setup.yaml` (every required setup question
marked answered: 39 each) and `cv.md`, the CV the setup was built from.

Try one in a scratch folder, so your own workspace is untouched:

```
export JOBKIT_WORKSPACE=/tmp/jobkit-demo
./jk init
cp examples/personas/nurse/{config.yaml,facts.md,resume.yaml,stories.md,setup.yaml} "$JOBKIT_WORKSPACE"/
cp examples/personas/nurse/cv.md "$JOBKIT_WORKSPACE"/uploads/
./jk setup-check                    # ready
./jk sweep --depth deep --explain   # live, read-only
./jk practice serve                 # then, in a second terminal: ./jk practice seed --count 3
```

Unset `JOBKIT_WORKSPACE` afterwards. The people are invented, so never
submit a real application from one of these workspaces.
