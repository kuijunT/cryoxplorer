# TCSP element replacement regressions

Read-only copies of the two actual failing MP templates from the local TCSP database.
Tests use only these committed copies and temporary resources; they never access production data.

| File | Composition | SHA256 |
|---|---|---|
| mp-2444.cif | GaRh | 77108e0c188e61e8cdf95079f8a630545b746f6d575fc7840816dd29047d3bb8 |
| mp-1476.cif | ScS | ef8786d2ffe417949298f7b134667468b336bedc9967189af3b2db41dc06b4a2 |

## SrTiO3 generation baseline

[SrTiO3-topn1-20261105](SrTiO3-topn1-20261105) contains eight reference candidates for a single
template formula. The export test reads the committed CIF files. The optional TCSP workflow
test also requires the external model and database.

The two upstream source snapshots under `work/` have a `.txt` suffix so they are treated as data.
The original manifest and provenance record the upstream filenames. The checksum list uses the
stored filenames. Run `sha256sum --check checksums.sha256` from the baseline directory to verify it.
