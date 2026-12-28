# Model parameters and evidence

[Machine-readable records](measurements/parameter-provenance.json) · [Model equations](THEORY.md) · [Configuration guide](GUIDE.md)

## Reading the inventory

The register contains **932 parameter records**, including **148 theory class constants**.
**676 parameters remain unverified**. These are assumptions unless stronger evidence is recorded.
There are **39 claims**, including **4 unverified claims** about the age means and
standard deviations in the default and benchmark settings.
Verification describes a specific number, operational rule or passage. It does not establish
that the model predicts real outcomes.

- **Assumption** means no matching numerical source was verified. This includes inherited defaults, scale choices and effects awaiting calibration. A theory can motivate a mechanism without estimating any of its coefficients.
- **Empirical** covers a source finding or an aggregate reproduced from the specified records. Applying a proxy to a different population or denominator is an additional assumption.
- **Calibrated** identifies the simulator's measured targeting curves. Both use the initial cohort denominator and equal seed weights. Each record gives the target, fitting and holdout seeds, and SHA-256 digests with LF line endings. Each holdout must identify its own training archive and use disjoint seeds.
  - The [current runs](measurements/dropout-horizons.json) and [current holdout](measurements/dropout-targeting-holdout.json) count everyone outside enrollment at the reporting horizon. The four status counts must add up to the cohort size and agree with the reported dropout count and rate in every semester.
  - The [legacy runs](measurements/legacy/dropout-horizons.json) and [legacy holdout](measurements/legacy/dropout-targeting-holdout.json) use cumulative withdrawals. They were measured at `40fd571` and preserved in [f8d5383](https://github.com/theaiagent/SynthEd/tree/f8d5383/docs/measurements).
- **Operational** covers execution settings, numerical conventions and institutional rules. Source-only checks of a seed or an update order verify the implementation choice alone.

A null unit means no independent measurement scale was identified. A null source, sample, passage or verification date means no corresponding evidence was established or it does not apply. A null code value with an expression records an unresolved dependency exactly as an expression. Claim rows have text instead of code values.

## What the literature supports

| Area | Evidence and boundary |
|---|---|
| Exhaustion, motivation and institutional settings | [Gonzalez et al. (2025), results before Table 2](https://doi.org/10.1371/journal.pone.0327643) concern variance in reported dropout intention in a Portuguese cross-sectional sample. The sample and variance are separate claim records. The study does not supply weekly exhaustion or self-determination weights, institutional scales, or a causal fraction of withdrawals. |
| Environmental pressure | Bean and Metzner motivate the topic. We found no verified numerical basis for the weekly shock probability, its work/family/stress modifiers or its duration in weeks. These are assumptions, as are Bäulke phase thresholds, recovery rules and trigger probabilities. |
| Persistence | Tinto integration coefficients, Kember cost-benefit weights, grading floor and semester carry-over fractions are assumptions. A fitted value for one institution would need its own sample, target and split. |
| Transactional distance | [Moore (1993), PDF p. 3](https://gc.scalahed.com/recursos/files/r161r/w23767w/AJUSTES/Theory%20of%20transactional%20distance.pdf#page=3) describes how structure and dialogue affect the autonomy demanded of learners. The signed sum, instructor responsiveness and clipping are model choices. |
| Persona associations | [Bidjerano and Dai (2007), pp. 74–75](https://doi.org/10.1016/j.lindif.2007.02.001) examined several strategies separately. That evidence cannot identify a latent conscientiousness–self-regulation coefficient. The generator uses the original pre-clipping model correlation. Employment does not enter the stress equation. |
| Education | [EducationUSA's FAQ](https://educationusa.state.gov/educationusa.state.gov/experience-studying-usa/us-educational-system/frequently-asked-questions-faqs.html) gives common pathways. Minimum completion ages, proportions and the gap distribution remain assumptions. |
| Grading | [Atatürk, Table 1](https://ataaof.edu.tr/storage/legacy/file/bagil_degerlendirme_sistemi_uygulama_esaslari.pdf#page=2) gives inclusive mean boundaries and CC/AA thresholds. [Yozgat Bozok, Tables 1–2](https://bozok.edu.tr/Dosya/1f7fafa1-3.pdf#page=3) uses strict lower boundaries. See [the guide](GUIDE.md#relative-grading-curve-based) for the distinct cohort rules, exclusions and outcome mapping. |
| Registration | The [UOC thesis, pp. 93, 133 and 137](https://openaccess.uoc.edu/server/api/core/bitstreams/5bf95d97-62f2-402a-a153-c5f563ec5359/content#page=137) distinguishes same-program returns from switches. The return criterion and removal period remain assumptions. See [the historical provisions](THEORY.md#registration-at-term-close). |

## Forced withdrawal

The two primary studies below describe departures in distance education. Neither isolates
unavoidable events among all students exposed for one semester or yields the model's
conditional distribution of mutually exclusive reasons.

- [Willging and Johnson (2004), Table 2 and pp. 114–115](https://doi.org/10.24059/olj.v8i4.1814) studied an online graduate program at the University of Illinois. Only 10 of the 28 leavers responded. They reported work changes and family problems among other reasons. Some supplied multiple main reasons.
- [Fozdar, Kumar and Kannan (2006), survey method and personal reasons, pp. 5 and 7](https://doi.org/10.19173/irrodl.v7i3.291) studied IGNOU BSc non-completers. The 68 respondents reported reasons including health problems. A proportion among survey respondents cannot identify the risk among all entrants.

All eight values remain modeling assumptions. The probability of an event over a full semester of exposure is **0.003**.
An earlier departure ends exposure, so the observed share can differ.
Conditional on the event, weights are **serious illness 0.30**, **family emergency 0.20**,
**forced relocation 0.15**, **career change 0.15**, **military deployment 0.10**,
**death 0.05** and **legal issues 0.05**. The exported `career_change` category
stays for compatibility. It represents a work change assumed to prevent continued study.
The model cannot infer whether the change was voluntary. The separate registration rules determine subsequent eligibility.

## Validation references

- The [original references](https://github.com/theaiagent/SynthEd/commit/aba9312c924b74c4a3fcba889be749185eb6ffc7) give no population for age 28 and SD 8. The [OULAD schema](https://research.stem.open.ac.uk/ouanalyse/open-dataset-more/) reports age bands. The benchmark overrides are also unsourced. The age check tests the configured generator.
- [Historical GPA settings](https://github.com/theaiagent/SynthEd/commit/58ae359fc6b39232443fe77a8ee59b7a9e931636) can be reproduced from all nonmissing `studentAssessment.score` values divided by 25. The mean and population SD round to 3.03 and 0.75. These rows weight assessments equally. They do not validate final transcript spread. The prior GPA check uses the generator's pre-clipping parameters. The [current extractor](GUIDE.md) can aggregate by enrollment, so it need not reproduce a historical row-weighted target.
- [Historical registration settings](https://github.com/theaiagent/SynthEd/commit/6944382fb292ef5838862830da0c5e89f4617939) use all `studentInfo` rows. Count only `Withdrawn` for the dropout proxy and the recorded gender codes for demographic shares. The same shares initialized the generator. Using them for people followed across semesters is an assumption. The three OULAD validation tolerances are also assumptions. Employment and the original scaling anchor remain unverified. The historical change mentions interpolation but lacks the original measurement archive and split.

## Reproduce and review

Run these from the repository root. No network, simulator import or private data is required for the first two commands.

```shell
python scripts/inventory_model_parameters.py
python scripts/inventory_model_parameters.py --check
python scripts/inventory_model_parameters.py --check --oulad-dir oulad
```

The optional last command checks the exact file hashes and aggregates from locally supplied
[public OULAD files](https://doi.org/10.1038/sdata.2017.171). There is no automatic download.

The parser reads named module and class constants, numeric and boolean dataclass defaults,
nested settings, benchmark and default course overrides, screening bounds, narrative weights
and calibration points under the model package.
Each key is `path::owner::name`, with JSON Pointer escaping for nested names.
Line moves do not change identities. A syntax error or duplicate key stops generation.
Presentation, exporters, documentation tooling, generic utilities, inline arithmetic literals, function argument
defaults and external configuration files are outside this pass. Claims cover quantitative
source attributions in the guide, theory text and withdrawal review. Internal simulation examples, counts of
software components and release history are outside that claim set. README links here.

After a change, review the JSON diff, update the summary and add a separate claim for
each new quantitative attribution. Full-text review is manual. A regenerated register
cannot verify a publication or establish a new model coefficient.
