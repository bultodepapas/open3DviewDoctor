# Publishing a GOLD display

The public sample has a separate lifecycle from private studies and experimental editions. The [application](../../../docs/guide/library.md#public-gold-demo) downloads only a reviewed release. This is a specific publication workflow for consented material. It is not a general de-identification tool.

## Prepare a candidate

Keep the source, intermediate files and candidate outside version control. Confirm permission for public redistribution of the chosen content. The current builder understands the sealed GOLD 03 schema. For another schema, review its input contract, comparison evidence and the display subset before extending the builder.

On the authorized Mac with the project environment and Apple Vision available, set GOLD to the selected sealed directory and WORK to a new private directory. Run locally from the repository root.

```sh
umask 077
swiftc experiments/spine-lab/demo/check_text.swift -o "$WORK/check-text"
.venv/bin/python experiments/spine-lab/demo/build.py "$GOLD" "$WORK/check-text" "$WORK/spine.json.gz"
```

The builder verifies the seal, retains only the named spinal meshes and recentres them together. It exports grayscale pixels within a spinal envelope. Both fast and accurate text recognition run on native and doubled crops. Any detection excludes the frame. A failed check or missing view blocks the build. No source headers, reports, original locations, free text, scanner labels or peripheral body meshes are copied. Relative transforms keep the images registered to the model. Residual identifiability from anatomy or undetected text is possible.

## Promote a reviewed version

1. Compare the candidate with the previous approved edition using the lab's checks and review limitations. Keep the earlier edition if the evidence is inconclusive. Confirm that the allowed structures, geometry, registered planes and visible content of the final copy are suitable for public display. Recheck the packaged bytes. Never upload the working directory or original exam.
2. Publish only the approved data file as **spine.json.gz** in a GitHub release with tag **demo-gold-NN-vR**. NN is the edition padded to two digits. R is a positive revision. Keep old assets immutable. The data file belongs outside Git.
3. Verify a public download against the locally reviewed SHA-256. Promote it by updating [demo_release.json](../../../src/trasluz/app/demo_release.json) on main. Increase the edition or its revision. Use format 1 only for compatible bundles. The application constructs its own URL from those numbers.
4. Test both a clean data directory and an offline restart. Confirm a deleted demo stays deleted. Run `.venv/bin/python -m pytest tests/app/test_app_demo.py` for synthetic checks. An installation with an earlier compatible app will see the promotion on its next successful release check.

To correct a release, publish a reviewed replacement with a higher revision. Removal from the download site cannot recall copies already distributed.
