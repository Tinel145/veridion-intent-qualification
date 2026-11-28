# Intent Qualification

## 1. Approach

The system answers two questions for every company it considers. Does the structured profile meet the explicit constraints? Does the profile provide evidence that the company plays the business role requested?

1. **Normalize the data.** The catalog contains 477 JSONL profiles. In 64, the address and primary NAICS are stored as string representations of dictionaries. The loader normalizes both forms and gives every record a stable identifier within this file. Country comes from the primary address. The loader retains field boundaries between offerings, descriptions, target markets, business models and industry codes.
2. **Compile the query.** The parser uses complete query forms for the 12 example intents. Several paraphrases, locations and numeric thresholds can vary. The output contains a topic and typed constraints. Numeric comparisons are strict. For example, a 1,000-person company fails a requirement for more than 1,000 employees.
3. **Apply structured constraints first.** A known contradiction eliminates a candidate. An unavailable value leaves the criterion unverified and prevents automatic qualification. The dataset is missing employee count in 188 profiles, founding year in 131, and revenue in 93.
4. **Retrieve candidates by meaning.** A local BGE-small-en-v1.5 encoder maps the query and company profiles into 384-dimensional vectors. Profile vectors are produced offline or at first startup and cached against a hash of the profile text. The engine initially selects up to 100 eligible profiles by cosine similarity. A strict search with no verified result then checks the remaining eligible profiles. The query embedding and one matrix–vector multiplication replace per-profile model inference at request time.
5. **Score evidence for the business criteria.** Field-aware rules evaluate each criterion as supported, partial or unverified. For battery supply, a manufacturing or supply term near a component in one offering or description sentence provides evidence of the requested role. A separate criterion checks electric vehicle applicability. For cosmetics packaging, the policy looks for a packaging supplier and for an application in cosmetics or personal care. The target market can support applicability without proving the supplier role. Each criterion includes traceable evidence excerpts.
6. **Rank and group.** The public search returns qualified candidates. The offline evaluator also retains candidates that require review. The sort uses the count of supported criteria, the sum of evidence strengths, then the number of supporting fields. Cosine similarity breaks ties between equal evidence scores, followed by the source line. Profiles are merged when normalized domain, name and country all agree. That rule protects distinct subsidiaries that share a domain but leaves some duplicate profiles with incomplete identifiers.

### Interpretation choices

| Query concept | Policy |
| --- | --- |
| Software company | Include publishers and firms with explicit software development services. A generic software solutions claim has less weight. |
| Location | Use the primary address in the dataset. Europe includes the UK and Switzerland. Scandinavia means Denmark, Norway and Sweden. The parser supports a separate, broader Nordic region. |
| Clean energy startup | Treat the requested founding year and employee limit as a reproducible proxy for startup status. The data usually contains no information about investment stage or ownership. |
| DTC cosmetics packaging | Assess whether a company could supply packaging suitable for the brand. Evidence of an existing DTC relationship is optional in this interpretation. |
| Fast-growing fintech | Require evidence of fintech activity, a banking substitute and growth. For automatic qualification, the growth rule looks for at least 20% growth in explicitly identified users, customers or revenue over a year. This uncalibrated policy is an assumption, and the dataset provides no validated time series. |
| Shopify or similar | Require merchant activity and evidence of use of Shopify or another named commerce platform in the supported list. A generic claim that an online store has a platform remains unverified. |
| Critical EV battery components | Use named production inputs such as active materials, electrolytes, separators or cells as the policy's working definition of critical components. |

## 2. Trade-offs and evaluation

The hybrid design uses a small local encoder for semantic retrieval and explicit policies for qualification. The encoder helps find nearby concepts. The policy resolves criteria that cosine similarity cannot enforce, such as a location, an employee threshold or a manufacturer versus a buyer. The bounded shortlist adds a recall trade-off. With only 477 profiles, the exhaustive rules-only run is practical and serves as an ablation. The grammar and evidence vocabulary still require maintenance. The strict interface reports an unsupported query separately from a recognized query with no verified match in the catalog. Dashboard reformulations are validated by the parser and ranked using the same local encoder. A reformulation preserves the parsed criteria. A broader alternative explicitly marks the requirement it relaxes or the wording it could not carry forward. The original search stays in place until the user chooses a suggestion and submits it.

The comparison uses four modes. TF-IDF cosine and dense cosine rank the entire catalog without qualification. Rules-only applies typed filters and evidence qualification to every eligible profile. Hybrid adds semantic shortlisting after typed filters and uses cosine for evidence-score ties. The evaluation pools the top five from each method for each supplied query, plus some extra cases. The 162 query–profile judgments are 0 for irrelevant, 1 for plausible or incomplete, and 2 for a supported match. The judgment rationales come from the supplied profiles and were prepared during development without external verification or an independent second annotator.

| Method | Macro judged-only nDCG@5 | Median query latency |
| --- | ---: | ---: |
| TF-IDF cosine | 0.504 | 0.75 ms |
| Dense cosine only | 0.650 | 21.89 ms |
| Exhaustive rules | 0.995 | 22.96 ms |
| Hybrid | 0.956 | 35.42 ms |

The evaluator calculates nDCG@5 on the judged subset, and the number of judged top-five slots out of 60 was 60 for TF-IDF, 60 for dense cosine, 58 for exhaustive rules and 57 for hybrid. The comparison is a development diagnostic because the same query families shaped the rules. The hybrid improves on naive dense similarity in this pool. Exhaustive rules score higher here, and some rankings also depend on the ordering of tied profiles in the supplied file. No grade-2 profile qualified by exhaustive rules was lost at the configured shortlist size in this labeled subset. Full-catalog recall remains unmeasured. For the clean-energy query the hybrid returned 18 qualified profiles versus 20 from exhaustive rules, so the shortlist does discard some qualified profiles.

Latency includes ranking over the loaded catalog and excludes startup, JSON serialization and the strict empty-shortlist fallback. The table below reports the offline run with a fixed shortlist. Each query was run 5 times. A warm model and cached-vector startup took about 1.7 seconds. The system makes zero external model calls after setup. A literal LLM-per-profile baseline could make up to 477 model calls per query on this file. The project does not claim a measured latency, cost or accuracy comparison against an LLM.

| Intent | Shortlisted | Qualified | Needs review |
| --- | ---: | ---: | ---: |
| Logistics in Romania | 26 | 4 | 2 |
| Public software, over 1,000 employees | 36 | 10 | 1 |
| Food and beverage manufacturers in France | 40 | 20 | 0 |
| Cosmetics packaging suppliers | 100 | 20 | 4 |
| US construction, revenue over USD 50M | 55 | 20 | 0 |
| Pharmaceutical companies in Switzerland | 43 | 34 | 0 |
| European B2B HR SaaS | 100 | 50 | 0 |
| Clean energy startups | 100 | 18 | 36 |
| Fast-growing European fintech | 100 | 0 | 7 |
| Commerce platform users | 100 | 0 | 28 |
| Scandinavian renewable equipment manufacturers | 84 | 39 | 14 |
| EV battery component suppliers | 100 | 24 | 18 |

### Follow-up stress tests

The follow-up checks use nine phrasings for supported intents and nine synthetic profiles with expected outcomes specified before execution. Seven phrasings mapped to the intended policy, including “Who makes food and drinks in France?” and “Which firms help cosmetics brands source their packaging?” The grammar rejected constraints it could not verify, such as purple logos and a multi-country logistics query. All nine profile outcomes matched expectations. In the packaging scenario, dense similarity ranked the skincare buyer ahead of the bottle maker. Qualification accepted the bottle maker and a packaging distributor while excluding the buyer. The other scenarios check a strict employee threshold, missing headcount and the distinction between a Shopify merchant and an integration vendor.

The sweep keeps the encoder, catalog and qualification rules fixed. It changes only the maximum shortlist size and compares against the qualified profiles from exhaustive rules. Counts are summed across the 12 original queries. The judged subset includes profiles labeled as supported matches that also qualify under exhaustive rules.

| Shortlist limit | Candidates checked | Exhaustive qualifications retained | Judged qualifications retained |
| ---: | ---: | ---: |
| 25 | 300 | 155 / 241 (64.3%) | 72 / 89 (80.9%) |
| 50 | 545 | 219 / 241 (90.9%) | 84 / 89 (94.4%) |
| 100 | 884 | 239 / 241 (99.2%) | 89 / 89 (100%) |

These results support retaining 100 as the default on this catalog. A limit of 50 checked 339 fewer candidates across the batch but omitted five supported matches that exhaustive rules qualified. The two losses at 100 came from the clean-energy query and were unjudged. The exhaustive reference measures agreement with the evidence policy. Catalog-wide recall remains unmeasured. The paraphrases test wording within known families, and the synthetic profiles are targeted regression cases.

Reproduce the checks with the stress test command in the README. The JSON report records per-query losses and post-embedding timings separately from model inference.

## 3. Error analysis

- **Cosmetics packaging role check.** In a controlled two-profile example, a cosmetics brand that buys packaging scored 0.800 by cosine similarity, ahead of the glass bottle manufacturer at 0.664. The hybrid qualified the manufacturer and excluded the buyer. The test suite also covers this role direction with fixed cosine scores to keep the regression independent of the model cache.

- **Brasov Industrial Portfolio, profile 21.** Qualified for Romanian logistics based on its warehousing evidence. Its profile emphasizes providing logistics facilities and leasing space. If the user expects a firm that physically handles and transports goods for customers, it is a borderline inclusion. A distinction between facility operator, landlord and transport provider would improve this query.
- **Leidos and Booz Allen, profiles 280 and 281.** Qualified under the software-services policy. The manual judgments grade them as partial because both profiles have broader systems integration or consulting activities and give limited evidence that software is the primary business. A stronger policy would check whether development is core to the profile, or ask whether services businesses are in scope when a product focus matters.
- **Phin and Folio, profiles 56 and 58.** Both are review candidates. Phin aggregates existing financial institutions and Folio uses a partner bank's infrastructure. The strength of the competition claim is debatable, and neither profile provides quantified growth. Time-stamped metrics and evidence about financial products would materially change this assessment.
- **EasyKassa, profile 48.** Still appears in commerce review because it develops e-commerce technology and the profile mentions the sector. The profile describes a software and payments provider. The dense baseline ranks it third, while the hybrid leaves it outside qualified results. A subject-aware check for merchant versus vendor could remove false leads from the review list too.
- **The Home Depot, profile 217.** The catalog supports that it sells online, but it gives no provider or platform stack. This is an example where review carries useful information. Confirming platform use would require an additional technology field or external enrichment.
- **E-Lyte, profile 331.** Makes battery electrolytes but stays in review because the profile ties them to battery chemistry and energy storage without making electric vehicle applicability explicit. This is a potential false negative for a buyer willing to consider suppliers with plausible adjacent applications.
- **RJETech, profiles 339 and 348.** Both are surfaced because one lacks a website and the source records identify different legal names. The shared operational name warrants an entity-resolution check before a reviewer counts them as distinct suppliers.

## 4. Scaling to 100,000 candidates per query

Today profile vectors are cached and a bounded heap selects the top eligible profiles after exact cosine scoring. The in-memory matrix still scales linearly with corpus size. At 100,000 candidates, build a vector index that supports metadata filters for country, listing status and numeric fields. Combine vector retrieval with a fielded lexical index for exact product names and codes, then qualify only the union of the shortlist. Measure candidate recall and latency while varying the shortlist size. In particular, track losses for supply-chain queries where a specialized component may be described with rare terms.

Reserve a model-based cross-encoder or batched LLM review for ambiguous shortlisted candidates after measuring its incremental quality and cost. Pass the criteria and supporting passages and require evidence per criterion. Cache normalized intents and checks by catalog version and report the percentage of queries and candidates that need the model. A larger, independently judged sample of unseen queries would guide these choices.

## 5. Failure modes and monitoring

High confidence can come from a noisy industry code, an offering that describes a customer, adjacent words that refer to separate activities, or a company record whose legal and operating identities differ. Data age can affect revenue, headcount and listing status. Single address fields can also hide suppliers with relevant operations in another country.

Monitor rates of unsupported queries, zero qualified results, missing hard-filter fields and profiles in review. Track p50/p95 latency and candidate counts by query family. Audit samples of top results and abstentions for role, geography, numeric consistency and duplicate entities. Preserve evidence and input snapshot references so an erroneous result can be reproduced. If an added retrieval stage reduces candidate recall for known positives, widen retrieval before tuning the reranker.
