# Intent Qualification

## 1. Approach

The system answers two questions for every company it considers. Does the structured profile meet the explicit constraints? Does the profile provide evidence that the company plays the business role requested?

1. **Normalize the data.** The catalog contains 477 JSONL profiles. In 64, the address and primary NAICS are stored as string representations of dictionaries. The loader normalizes both forms and gives every record a stable identifier within this file. Country comes from the primary address. The loader retains field boundaries between offerings, descriptions, target markets, business models and industry codes.
2. **Compile the query.** The parser uses complete query forms for the 12 example intents. Several paraphrases, locations and numeric thresholds can vary. The output contains a topic and typed constraints. Numeric comparisons are strict. For example, a 1,000-person company fails a requirement for more than 1,000 employees.
3. **Apply structured constraints first.** A known contradiction eliminates a candidate. An unavailable value leaves the criterion unverified and prevents automatic qualification. The dataset is missing employee count in 188 profiles, founding year in 131, and revenue in 93.
4. **Score evidence for the business criteria.** Field-aware rules evaluate each criterion as supported, partial or unverified. For battery supply, a manufacturing or supply term near a component in one offering or description sentence provides evidence of the requested role. A separate criterion checks electric vehicle applicability. For cosmetics packaging, the policy looks for a packaging supplier and for an application in cosmetics or personal care. The target market can support applicability without proving the supplier role. Each criterion includes traceable evidence excerpts.
5. **Rank and group.** Qualified candidates come first, followed by candidates that require review. Within each group, the sort uses the count of supported criteria, the sum of evidence strengths, then the number of supporting fields. The source line breaks remaining ties. Profiles are merged when normalized domain, name and country all agree. That rule protects distinct subsidiaries that share a domain but leaves some duplicate profiles with incomplete identifiers.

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

The rules are deterministic, require no model inference and make decisions inspectable. They can be tuned from individual failures. Their vocabulary and query grammar require maintenance. An unseen query structure is rejected explicitly. The policy can miss equivalent wording within supported queries, and local phrase matches cannot reliably resolve the business role in a complex sentence.

The comparison baseline uses a TF-IDF cosine ranker over profile text and place codes. It has no structured filtering or business-role checks. The evaluation combines the top five results from both methods for each supplied query with a few additional cases from the dataset. Its 115 relevance judgments use grades of 0 for irrelevant, 1 for plausible or incomplete, and 2 for a supported match. Judgment rationales are in the CSV. They were prepared from the supplied descriptions and fields during development, with no external verification or independent second annotator.

The evaluator measures nDCG@5 on the ranked judged subset and also reports judgment coverage in the actual top five. For this run all five positions were judged for both systems on all 12 queries. Macro nDCG@5 was **0.5043** for TF-IDF and **0.9946** for qualification. This comparison is a development-set diagnostic. The same query families shaped the criteria and the judgments, so the score cannot estimate performance on unseen intents or measure catalog-wide recall. The label pool includes review candidates in the ranking because finding a plausible company can still be useful when the data cannot establish all requirements.

On this machine, with the catalog in memory and 20 repetitions per query, median latency was about **0.2 ms** for TF-IDF and **8 ms** for qualification. The TF-IDF index took about **35 ms** to build. The timing excludes file loading and JSON rendering. Qualification performs more work than lexical ranking and makes zero external model calls. An LLM-per-company approach at 477 profiles would require up to 477 model judgments per query. No LLM latency, price or accuracy benchmark was run.

| Intent | Qualified | Needs review |
| --- | ---: | ---: |
| Logistics in Romania | 4 | 2 |
| Public software, over 1,000 employees | 10 | 1 |
| Food and beverage manufacturers in France | 20 | 0 |
| Cosmetics packaging suppliers | 20 | 6 |
| US construction, revenue over USD 50M | 20 | 0 |
| Pharmaceutical companies in Switzerland | 34 | 0 |
| European B2B HR SaaS | 50 | 0 |
| Clean energy startups | 20 | 45 |
| Fast-growing European fintech | 0 | 8 |
| Commerce platform users | 0 | 47 |
| Scandinavian renewable equipment manufacturers | 41 | 12 |
| EV battery component suppliers | 24 | 18 |

## 3. Error analysis

- **Brasov Industrial Portfolio, profile 21.** Qualified for Romanian logistics based on its warehousing evidence. Its profile emphasizes providing logistics facilities and leasing space. If the user expects a firm that physically handles and transports goods for customers, it is a borderline inclusion. A distinction between facility operator, landlord and transport provider would improve this query.
- **Leidos and Booz Allen, profiles 280 and 281.** Qualified under the software-services policy. The manual judgments grade them as partial because both profiles have broader systems integration or consulting activities and give limited evidence that software is the primary business. A stronger policy would check whether development is core to the profile, or ask whether services businesses are in scope when a product focus matters.
- **Phin and Folio, profiles 56 and 58.** Both are review candidates. Phin aggregates existing financial institutions and Folio uses a partner bank's infrastructure. The strength of the competition claim is debatable, and neither profile provides quantified growth. Time-stamped metrics and evidence about financial products would materially change this assessment.
- **EasyKassa, profile 48.** Still appears in commerce review because it develops e-commerce technology and the profile mentions the sector. The profile describes a software and payments provider. A subject-aware check for merchant versus vendor would reduce these false leads.
- **The Home Depot, profile 217.** The catalog supports that it sells online, but it gives no provider or platform stack. This is an example where review carries useful information. Confirming platform use would require an additional technology field or external enrichment.
- **E-Lyte, profile 331.** Makes battery electrolytes but stays in review because the profile ties them to battery chemistry and energy storage without making electric vehicle applicability explicit. This is a potential false negative for a buyer willing to consider suppliers with plausible adjacent applications.
- **RJETech, profiles 339 and 348.** Both are surfaced because one lacks a website and the source records identify different legal names. The shared operational name warrants an entity-resolution check before a reviewer counts them as distinct suppliers.

## 4. Scaling to 100,000 candidates per query

Today the engine normalizes the catalog once per batch, applies cheap typed checks before text checks, then sorts surviving candidates. For a service, move normalization into ingestion and index country, listing status and numeric fields. Store searchable fields separately so offerings, industry and descriptions can be queried and weighted independently. Use a fielded lexical index and synonyms to generate a high-recall shortlist for the remaining business criteria. Evaluate candidate recall before turning retrieval into a hard gate, particularly for the supplier queries. Use a bounded top-k priority queue after deduplication when only the first results are needed.

Reserve a model-based cross-encoder or batched LLM review for ambiguous shortlisted candidates after measuring its incremental quality and cost. Pass the criteria and supporting passages and require evidence per criterion. Cache normalized intents and checks by catalog version and report the percentage of queries and candidates that need the model. A larger, independently judged sample of unseen queries would guide these choices.

## 5. Failure modes and monitoring

High confidence can come from a noisy industry code, an offering that describes a customer, adjacent words that refer to separate activities, or a company record whose legal and operating identities differ. Data age can affect revenue, headcount and listing status. Single address fields can also hide suppliers with relevant operations in another country.

Monitor rates of unsupported queries, zero qualified results, missing hard-filter fields and profiles in review. Track p50/p95 latency and candidate counts by query family. Audit samples of top results and abstentions for role, geography, numeric consistency and duplicate entities. Preserve evidence and input snapshot references so an erroneous result can be reproduced. If an added retrieval stage reduces candidate recall for known positives, widen retrieval before tuning the reranker.
