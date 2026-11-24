# Third-party methods and references

Last verified: 2026-11-11. This is the central citation register for scientific methods used by CryoXplorer,
not an exhaustive inventory of Python dependencies. Cite the methods, software, model checkpoints and datasets
actually used in your calculation. Installation requirements remain in the [installation guide](installation.md).

## Attribution and scope

TCSP's template-substitution algorithm and BERTOS's learned oxidation-state model are third-party research,
not original CryoXplorer algorithms. AIRSS random structure generation and pymatgen structural analysis likewise
belong to their respective authors and contributors.

CryoXplorer provides integration: resource configuration, local inference adaptation, CELL export, candidate
validation, error reporting, CLI task management, local/Slurm execution, immutable records, recovery and evaluation.
Its structure-level substitution fix and other adapter changes do not transfer ownership of the original method.
A CryoXplorer run is not automatically a reproduction of every stage or benchmark reported by an upstream paper.

Registered generators are AIRSS, TCSP, PyXtal, MatterGen and CrystalFlow. The model Generators use third-party
pretrained sampling algorithms, not CryoXplorer-original models. An AIRSS `--seed-cell` is distinct from a TCSP
reference-crystal template used for element substitution. Neither is a separate formula-list input mode.

## TCSP 2.0: template-based crystal structure prediction

- **Authors/team:** Lai Wei, Rongzhi Dong, Nihang Fu, Sadman Sadeed Omee and Jianjun Hu;
  Machine Learning and Evolution Laboratory, University of South Carolina.
- **Official repository and citation instructions:** [usccolumbia/TCSP](https://github.com/usccolumbia/TCSP#citation).
- **Adapted source:** TCSP 2.0, commit
  [`428dc70cf1844252f2e950796c5e96819911dcad`](https://github.com/usccolumbia/TCSP/tree/428dc70cf1844252f2e950796c5e96819911dcad),
  recorded in [core.py](../src/cryoxplorer/generation/tcsp/core.py).
- **Method/use:** selects chemically compatible crystal templates using composition, oxidation-state evidence
  and element similarity, then substitutes elements to construct candidates. CryoXplorer adapts the normal
  oxidation-state generation path into an ordered, unrelaxed candidate library. Relaxation and matching are
  separate CryoXplorer workflow choices; upstream CHGNet relaxation is not part of this generator adapter.

**Primary citation:** Lai Wei, Rongzhi Dong, Nihang Fu, Sadman Sadeed Omee and Jianjun Hu.
“TCSP 2.0: Template based crystal structure prediction with improved oxidation state prediction and chemistry
heuristics.” *Computational Materials Science* **261**, 114317 (2026).
[DOI: 10.1016/j.commatsci.2025.114317](https://doi.org/10.1016/j.commatsci.2025.114317).
The journal issue year is **2026**, despite **2025** appearing in the DOI.

```bibtex
@article{wei2026tcsp2,
  author = {Wei, Lai and Dong, Rongzhi and Fu, Nihang and Omee, Sadman Sadeed and Hu, Jianjun},
  title = {{TCSP} 2.0: Template based crystal structure prediction with improved oxidation state prediction and chemistry heuristics},
  journal = {Computational Materials Science},
  volume = {261},
  pages = {114317},
  year = {2026},
  doi = {10.1016/j.commatsci.2025.114317}
}
```

**Original method/background:** Lai Wei, Nihang Fu, Edirisuriya M. D. Siriwardane, Wenhui Yang,
Sadman Sadeed Omee, Rongzhi Dong, Rui Xin and Jianjun Hu. “TCSP: a Template-Based Crystal Structure Prediction
Algorithm for Materials Discovery.” *Inorganic Chemistry* **61**(22), 8431–8439 (2022).
[DOI: 10.1021/acs.inorgchem.1c03879](https://doi.org/10.1021/acs.inorgchem.1c03879).
The [author manuscript](https://par.nsf.gov/servlets/purl/10359253) verifies the original publication.
Cite this when discussing the method's origins; it does not replace the TCSP 2.0 citation for this adapter.
The upstream repository also advertises TCSP 3.0; that is not the implementation adapted here.

**License/source notice:** adapted TCSP source retains its
[MIT notice](../src/cryoxplorer/generation/tcsp/LICENSE-TCSP.txt), copyright 2025 MLEG.
Keep that notice; this reference page does not replace it. Check separately the terms for external templates,
embeddings and model files obtained for a run.

## BERTOS: oxidation-state prediction used by TCSP

- **Team:** Machine Learning and Evolution Laboratory, University of South Carolina.
- **Official repository:** [usccolumbia/BERTOS](https://github.com/usccolumbia/BERTOS).
- **Method/use:** a BERT-based model predicts oxidation states from chemical composition. The TCSP adapter
  consumes locally supplied BERTOS weights and tokenizer assets through official Transformers APIs.
  CryoXplorer's [inference adapter](../src/cryoxplorer/generation/tcsp/bertos.py) is independently implemented;
  it does not import or copy the upstream GPL-3.0 inference script. The model and scientific method remain BERTOS work.

**Citation:** Nihang Fu, Jeffrey Hu, Ying Feng, Gregory Morrison, Hans-Conrad zur Loye and Jianjun Hu.
“Composition Based Oxidation State Prediction of Materials Using Deep Learning Language Models.”
*Advanced Science* **10**(28), 2301011 (2023).
[DOI: 10.1002/advs.202301011](https://doi.org/10.1002/advs.202301011).
Cite this alongside TCSP 2.0 when using the BERTOS-based generation path.

```bibtex
@article{fu2023bertos,
  author = {Fu, Nihang and Hu, Jeffrey and Feng, Ying and Morrison, Gregory and {zur Loye}, Hans-Conrad and Hu, Jianjun},
  title = {Composition Based Oxidation State Prediction of Materials Using Deep Learning Language Models},
  journal = {Advanced Science},
  volume = {10},
  number = {28},
  pages = {2301011},
  year = {2023},
  doi = {10.1002/advs.202301011}
}
```

## AIRSS and AIRSSpy

- **Originators:** Chris J. Pickard and Richard J. Needs; see the
  [Cambridge Materials Theory Group](https://www.mtg.msm.cam.ac.uk/Codes/AIRSS) and
  [official AIRSS documentation](https://airss-docs.github.io/).
- **Repository clarification:** the verified [AIRSS documentation GitHub repository](https://github.com/airss-docs/airss-docs.github.io)
  hosts documentation, not the AIRSS numerical source. Obtain AIRSS through its official distribution links;
  no numerical-source GitHub URL is asserted here.
- **Method/use:** constrained random initial structures are generated with AIRSS `buildcell`; optional relaxation
  uses the configured backend. CryoXplorer controls execution and records, rather than reimplementing AIRSS.
- **AIRSSpy:** Bonan Zhu and upstream contributors maintain
  [zhubonan/airsspy](https://github.com/zhubonan/airsspy), whose `ap` interface is invoked by the workflow.
  This is a separate software project from AIRSS and CryoXplorer. No separate journal paper/DOI was identified in
  its inspected README; acknowledge the software URL and version rather than inventing a citation.

**AIRSS review citation:** Chris J. Pickard and R. J. Needs. “Ab initio random structure searching.”
*Journal of Physics: Condensed Matter* **23**(5), 053201 (2011).
[DOI: 10.1088/0953-8984/23/5/053201](https://doi.org/10.1088/0953-8984/23/5/053201).
See the [official citation guidance](https://airss-docs.github.io/#licence-and-citation) for the original 2006
publication and other relevant AIRSS papers. Using a machine-learning relaxation backend does not make a
CryoXplorer calculation a DFT calculation merely because the generator is called AIRSS.

## PyXtal: symmetry-constrained atomic structure generation

- **Original software:** [MaterSim/PyXtal](https://github.com/MaterSim/PyXtal), MIT; the optional integration uses 1.1.5.
- **Primary citation:** Scott Fredericks, Kevin Parrish, David Sayre and Qiang Zhu.
  “PyXtal: A Python library for crystal structure generation and symmetry analysis.”
  *Computer Physics Communications* **261**, 107810 (2021).
  [DOI: 10.1016/j.cpc.2020.107810](https://doi.org/10.1016/j.cpc.2020.107810).
- **Use:** calls the original atomic `from_random` API with fixed composition and space group; CryoXplorer supplies
  bounded sampling, explicit formula-unit counts, output verification and its existing workflow integration.
  The generation algorithm and symmetry tables belong to PyXtal's authors, not CryoXplorer.
  This integration does not invoke PyXtal's molecular, training, optimization or other optional scientific workflows.

## MatterGen: diffusion-based crystal generation

- **Source/team:** [Microsoft MatterGen](https://github.com/microsoft/mattergen), Microsoft Research and collaborators;
  integration pins `92423660a8bd70e83679086e88f88596d484dc16`, MIT source/model release.
- **Citation:** Zeni, Pinsler, Zügner et al., “A generative model for inorganic materials design.”
  *Nature* **639**, 624–632 (2025). [DOI: 10.1038/s41586-025-08628-5](https://doi.org/10.1038/s41586-025-08628-5).
- **Use/ownership:** native pretrained diffusion sampling produces unrelaxed structures; CryoXplorer supplies local
  asset checks, external Python handoff, output verification and workflow integration. Training, fine-tuning,
  upstream relaxation and evaluation are not invoked. Chemical-system conditioning does not fix stoichiometry.

## CrystalFlow: flow-based crystal generation

- **Source/team:** [ixsluo/CrystalFlow](https://github.com/ixsluo/CrystalFlow), the CrystalFlow authors/contributors;
  source pins `9c25ff0245d787efd87c9d1d797a8968443608cc`, weights from v1.0.0-alpha.1.
- **Citation:** Luo, Wang, Wang et al., “CrystalFlow: a flow-based generative model for crystalline materials.”
  *Nature Communications* **16**, 9267 (2025).
  [DOI: 10.1038/s41467-025-64364-4](https://doi.org/10.1038/s41467-025-64364-4).
- **Use/ownership:** calls the original CSP/DNG sampling functions, preserving fixed-cell counts or the DNG atom-count
  prior. CryoXplorer provides integration and CELL conversion; it does not claim the flow algorithm or pretrained models.
  Source is MIT; separate checkpoint redistribution terms remain unresolved, so no weights are bundled here.

## pymatgen: structure representation and matching

- **Team:** the pymatgen development community, led by Shyue Ping Ong; the project originated at MIT/LBNL
  and is maintained by contributors across institutions.
- **Official repository/citation guidance:** [materialsproject/pymatgen](https://github.com/materialsproject/pymatgen).
- **Method/use:** periodic structure and composition objects, CIF I/O, symmetry analysis, simultaneous species
  substitution and `StructureMatcher` comparison. CryoXplorer supplies workflow-level matching/reporting logic,
  not a new crystal-matching algorithm.

**Foundational citation:** Shyue Ping Ong, William Davidson Richards, Anubhav Jain, Geoffroy Hautier,
Michael Kocher, Shreyas Cholia, Dan Gunter, Vincent L. Chevrier, Kristin A. Persson and Gerbrand Ceder.
“Python Materials Genomics (pymatgen): A robust, open-source python library for materials analysis.”
*Computational Materials Science* **68**, 314–319 (2013).
[DOI: 10.1016/j.commatsci.2012.10.028](https://doi.org/10.1016/j.commatsci.2012.10.028).
Also consult upstream citation guidance for newer overview papers and feature-specific references applicable
to the installed version.

## Maintaining this register

For each newly integrated scientific method, add its actual integration status, authors/team, verified official
repository, full paper citation and DOI (or explicitly state what is unverified), a short description of its use,
source revision where available, and links to retained notices. Prefer publisher metadata and upstream citation
instructions. Distinguish journal issue years from preprint or online-first dates.

Keep full citations here; installation and usage guides should link here rather than maintain parallel bibliographies.
Historical archived documents remain unchanged. License files must remain in their required locations.
For optional relaxation engines, foundation-model checkpoints, embeddings and template databases, additionally
follow their own citation instructions and report the exact resources used; this initial register does not claim
complete coverage of every runtime dependency or external resource. New entries should document actual use,
not imply support for planned generators.
