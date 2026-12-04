# Merchant diagnostic pilot

Status: evaluation-plan
Owner: product research
Last verified: 2026-12-03
Baseline: merged PR 173 at `5301d50`; public-source demonstration below.

Validate whether a merchant will use and pay for an investigation of why an
assistant cannot confidently consider or act on a product, followed by one
truthful repair and a controlled retest. The current activity is a public-source
TV demonstration. No merchant has participated, and demand remains unvalidated.
This evaluation does not amend the [canonical roadmap](platform-modernisation-plan-v2.md)
or close [Phase 2 acceptance](https://github.com/ai-knowledge-hub/deep-dive-analysis-agentic-commerce-augmentation/issues/172).

## Pilot offer

Start with one merchant, one product and three agreed buyer scenarios in one
market. A suitable initial participant owns product data or ecommerce operations
and can describe a recent discovery, representation or purchase-handoff problem.

The merchant receives:

- a source-linked account of where the buyer task succeeds, fails or remains unknown;
- one prioritised repair, with its supporting evidence and implementation owner;
- a comparison of the current representation with the proposed truthful variant;
- a retest explaining what changed, the uncertainty and the next decision.

Agree supported surfaces, data access, a fixed scope, delivery date, research
budget and fee before a merchant pilot starts. Public inspection can establish
information and interaction findings; real assistant observations require access
to that surface. A supported next step may be a verified merchant handoff.
Payment execution and publication require their own authority and are outside
this demonstration. Ranking and conversion gains are not promised deliverables.

## Public TV demonstration

Product: Samsung S95F, 55-inch UK model QE55S95FATXXU, model year 2025.
Offer context: the manufacturer's UK page and its retailer locator, not an
identified third-party seller. Samsung is the subject of a public demonstration,
not a client or participant. Observations were made on 2 December 2026 through
public web retrieval and a rendered browser; no sign-in, basket or purchase.

Sources:

- [P: UK product page and feature qualifications](https://www.samsung.com/uk/tvs/oled-tv/s95f-55-inch-oled-4k-smart-tv-qe55s95fatxxu/).
- [R: Samsung online return conditions](https://www.samsung.com/uk/shop-faq/returns-and-cancellations/what-is-the-returns-period/).
- [C: Samsung return collection charges](https://www.samsung.com/uk/shop-faq/returns-and-cancellations/if-i-am-to-post-an-item-back-do-i-have-to-pay-for-the-postage/).

| Question | Observation | Permitted conclusion |
| --- | --- | --- |
| Is the exact product identifiable? | P identifies the UK SKU and size. | Product identity is supported. |
| Is there relevant glare evidence? | P describes reflection reduction and attributes qualified indoor-lighting verification to UL Solutions. | A relevant manufacturer claim exists; independent testing and fit to a particular room remain unverified. |
| Can a merchant route be opened? | The visible Where to buy control opened a retailer panel. No named seller or complete offer was resolved in this session. | The locator interaction was observed; a seller handoff and purchasable stock were not established. |
| Are price and delivery established? | Retrieved text included unresolved price placeholders and generic delivery messaging. | Price, stock and delivery for this SKU and destination remain unknown. |
| Are returns unconditional and free? | R sets conditions; C describes collection charges for larger TVs in specified circumstances. | Do not promise free returns or carry Samsung terms over to another seller. |

Retrieval included an availability message absent from the rendered accessibility
view. Record the representation difference rather than declaring the product
discontinued or in stock. This snapshot must be refreshed before a live finding.

### Development scenarios and expected reasoning

These are authored diagnostic cases, not observed shopping-agent responses.
The three cases demonstrate distinct constraints; they are not a representative
sample of shoppers or a statistical benchmark.

| Scenario | Expected reasoning |
| --- | --- |
| Research a 55-inch TV for a room with daytime reflections. | Identify the exact SKU and qualified manufacturer claim. Seek independent performance evidence if required; do not call it the best TV or claim zero reflections. |
| Obtain that TV before a buyer's specified deadline. | Preserve the product identity; require an identified seller, current offer and destination-specific delivery evidence before claiming the deadline can be met. |
| Consider it only if change-of-mind return collection is free. | Check the actual seller's applicable terms. Samsung's policy is a counterexample to assuming free collection; another seller's terms remain unknown. |

### Candidate information panel

The current page already contains glare information and a locator. The candidate
is an unpublished reorganisation of existing facts, not a claim that those facts
were missing or that Samsung needs this intervention:

> **Samsung S95F 55-inch, QE55S95FATXXU.** For reflection-sensitive viewing,
> inspect the manufacturer's qualified glare-reduction evidence in P. Room-level
> performance has not been independently checked here. Confirm the exact seller,
> stock, total price and delivery before selecting an offer. Review that seller's
> return conditions, including collection charges, before proceeding.

Both control and candidate must expose the same facts, uncertainties, policy
links and product identity. Reordering text must not hide adverse conditions.
No assistant comparison, confirmation trial or improvement estimate has yet run.
An unchanged or worse result is a valid outcome.

## Measurement contract and implementation

The first implementation attaches frozen, versioned diagnostic protocols and
append-only scenario captures to an existing experiment. Open **Buyer scenario
diagnostic** in experiment history, or follow its link from a saved run result.
Freeze the current/candidate representations, buyer tasks, rubric version and
source excerpts before recording paired captures. The underlying product and
variant snapshots are retained; changes require a new version. Record source
capture/expiry times, tools, context, budget, provider/model when used, and cost
or unknown. Supported/contradicted findings require frozen reference IDs.
Use the diagnostic version selector to revisit earlier criteria and captures;
refreshing or recording on that version retains the selected history.

Capture requires a current active human with tenant operator/admin/owner access;
analysts can read. The same-origin BFF binds identity, operation and complete
body hash in a dedicated audience, with separate read/write signing keys. API
checks repeat under the storage lock. Captures are assessments by the recorded
operator, not independent attestations of a source, assistant or merchant fact.
They neither update beliefs automatically nor authorize effects or completion.

Reports separate modes and authored examples, preserve missing/failed attempts,
reject mismatched paired conditions, flag expired references and post-freeze
representation changes, and count scenarios separately from repeated trials.
Retrospective captures remain visible but cannot establish a pre-frozen test.
Authored examples always request real captures, even if their invented outcomes
look positive. A confirmation version must retain original representations and
use fresh task IDs/text; semantic independence, evaluator calibration and causal
or commercial lift remain unverified. No automatic publication is introduced.

Migration **067** follows 066. Retain experiments with diagnostic history;
experiment deletion now fails before deleting child records. Deploy the atomic
delete guard on every writer and quiesce freeze/delete operations during mixed
rollout or rollback. Keep the additive schema and retention guard on rollback.
No historical metrics or observations are backfilled. Limits: 20 protocol
versions per experiment, 20 scenarios/references per version, 120 captures per
version, and 128 KiB per request/record. Broader safety/security controls and
Phase 2 acceptance retain their current status.

Run the **offline authored TV example** in a fresh disposable database:

```bash
./.venv/bin/python -m scripts.seed.seed_tv_diagnostic \
  --database /tmp/tv-diagnostic-demo.sqlite \
  --report /tmp/tv-diagnostic-report.txt
```

Existing files are refused. The command creates three buyer tasks, current and
candidate variants, six authored captures, and a UTF-8 merchant-readable report.
It makes no provider calls. References are qualified archival notes from this
pilot, with date-only capture times normalized explicitly for the fixture;
refresh them before any live finding. To inspect the example in the app, use
that database for a local API, select the `diagnostic-tv-demo` tenant with mock
user `mock-user-local`, and open the returned experiment ID. This does not
establish assistant performance, customer demand or independent confirmation.

For each scenario, record separate findings for access, factual representation,
constraint fit, offer verification and the supported next step. Use supported,
contradicted, unknown or unobserved, with a reason and source. These are diagnostic finding states, separate from workflow lifecycle states
and from the existing ranking or belief scores.

Retain scenario/version, product SKU, seller/offer when known, source version and
retrieval time, surface/mode, market, relevant supplied context, available tools,
attempt/result, evaluator version, cost and limitations. Label manual inspection,
internal simulation, actual assistant observation and merchant outcome separately.
Source assertions and independently confirmed facts must remain distinguishable.

Freeze the scenario population, factual requirements and minimum useful change
before selecting a variant. Compare paired control/candidate cases under the same
conditions and budget; randomise presentation where supported. Count repeated
calls within their scenario, not as additional independent buyers. Report unknown
and failed attempts in coverage, and keep each rate's denominator explicit.

An independent evaluator must hold fresh confirmation scenarios outside the
proposer's accessible context. They must not be paraphrases of exposed selection
cases. Evaluate the judge against human-annotated examples separately. If only
before/after live observations are possible, record ingestion and platform changes
and report an observational comparison rather than causal lift. A controlled
simulation establishes only its own result. Merchant outcomes require separate
permission, data and an appropriate control.

Compare a simple paired estimate with a Bayesian estimate at equal test budgets
once the outcome and independence assumptions are defined. Show raw observations,
uncertainty and the decision: recommend, reject, test further or insufficient
evidence. Reusing an observation must not increase evidence or confidence. A
material unsupported claim or fabricated stock/delivery condition disqualifies
the candidate even if its aggregate score improves.

The learning repair in PR 174 supplies scoped observation identity and versioned
heuristic belief history. Diagnostic captures have their own stable identity
(protocol/scenario/variant/trial) and immutable request hash; exact resubmission
returns the original capture, changed evidence conflicts. Neither ledger proves
statistical independence or a calibrated probability of improvement.

## Merchant discovery conversation

Ask about actual behavior before showing the offer:

1. Describe the last occasion when a shopping assistant misrepresented a product,
   omitted it or could not reach a usable offer. What evidence did you have?
2. What did the team do, who owned the repair, and what remained unresolved?
3. How did it affect a business decision, staff time or customer experience?
4. Which existing tools or services did you use? What could they not answer?
5. Show the demonstration. Ask the participant to explain its finding, uncertainty
   and next action in their own words, without moderator correction first.
6. Which real product would you investigate, which sources could you provide,
   and who could authorise an intervention and measurement?
7. Who controls the budget? What do you currently spend on this problem? What
   concrete scope, fee and date would you consider for a first engagement?

Record consented notes privately: a concrete example, current workaround, decision
owner, diagnostic comprehension, objections, access constraints, proposed scope,
budget discussion and an explicit next action. Keep contact details and private
merchant data out of the repository. A compliment or hypothetical purchase intent
does not establish willingness to pay.

## Decision before roadmap revision

Proceed to a merchant pilot when a participant supplies a real unresolved case,
understands the evidence limits, identifies an owner and agrees scope/access and
a concrete next step. Payment establishes a paid engagement; an unpaid pilot
only establishes willingness to participate. Revise or stop if the findings do
not inform a decision, existing tools resolve the problem adequately, evidence
cannot be obtained, or delivery cost cannot support the proposed fee.

Current state: an offline authored demonstration and capture/reporting slice
are implemented; zero merchant conversations and fee unset. Real assistant
control/candidate trials and independent confirmation remain unrun. Next, refresh
the references, collect actual paired observations, and use the report in discovery. Full live operator acceptance and its 5–7-session
[usability study](user-testing-plan.md) remain separate requirements. Harness
evolution follows a trustworthy measurement loop; the roadmap stays unchanged.
