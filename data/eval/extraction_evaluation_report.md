# Solara Phase 2 — Extraction Validation Report

**Generated:** 2026-05-06 18:36:34
**Documents validated:** 33
**Total sections extracted:** 3,854
**Validation method:** Word-overlap + Keyword verification + LLM-as-Judge (Claude Haiku 4.5)

## Executive Summary

**29/33** documents passed validation (88% pass rate).
**3** documents flagged with warnings (minor issues, safe with review).
**1** documents failed validation (re-extraction recommended).

## Aggregate Scores

| Metric | Score | Status |
|--------|-------|--------|
| Content Faithfulness | 100.0% | PASS |
| Coverage | 98.3% | PASS |
| Keyword Accuracy | 95.6% | PASS |
| LLM-as-Judge | 80.0% | WARN |

## Per-Document Results

| Document | Sections | Faithfulness | Coverage | Keywords | LLM | Result |
|----------|----------|-------------|----------|----------|-----|--------|
| cancer-care-and-your-rights-cancer-counc | 97 | 100% | 99% | 95% | 65% | FAIL |
| cancer-and-your-finances-cancer-council- | 128 | 100% | 98% | 99% | 75% | WARN |
| cancer-council-booklet-brain-cancer | 138 | 100% | 99% | 95% | 80% | WARN |
| cancer-council-booklet-bladder-cancer | 131 | 100% | 98% | 91% | 85% | WARN |
| cancer-council-booklet-thyroid-cancer | 56 | 100% | 96% | 92% | — | PASS |
| understanding-cancer-support-groups | 118 | 100% | 99% | 92% | — | PASS |
| cancer-council-booklet-cancer-pain | 92 | 100% | 98% | 92% | — | PASS |
| cancer-council-booklet-uterine-cancer | 78 | 100% | 97% | 93% | — | PASS |
| understanding-immunotherapy | 76 | 100% | 97% | 94% | — | PASS |
| cancer-council-booklet-stomach-oesophage | 76 | 100% | 98% | 95% | — | PASS |
| cancer-council-booklet-understanding-rad | 134 | 100% | 99% | 95% | — | PASS |
| cancer-council-booklet-breast-cancer | 225 | 100% | 99% | 95% | 95% | PASS |
| understanding-emotions-and-cancer-cancer | 119 | 100% | 98% | 96% | — | PASS |
| cancer-council-booklet-surgery | 100 | 100% | 99% | 96% | — | PASS |
| cancer-council-booklet-understanding-che | 82 | 100% | 98% | 96% | — | PASS |
| cancer-council-booklet-prostate-cancer | 111 | 100% | 99% | 96% | — | PASS |
| cancer-council-booklet-ovarian-cancer | 128 | 100% | 99% | 96% | — | PASS |
| understanding-clinical-trials-and-resear | 73 | 100% | 98% | 96% | — | PASS |
| cancer-council-booklet-liver-cancer | 115 | 100% | 98% | 96% | — | PASS |
| cancer-council-booklet-myeloma | 95 | 100% | 98% | 96% | — | PASS |
| cancer-council-booklet-pancreatic-cancer | 95 | 100% | 99% | 96% | — | PASS |
| cancer-council-booklet-complementary-the | 99 | 100% | 99% | 96% | — | PASS |
| cancer-council-booklet-kidney-cancer | 84 | 100% | 97% | 96% | — | PASS |
| cancer-council-booklet-head-and-neck-can | 150 | 100% | 98% | 97% | — | PASS |
| cancer-council-booklet-palliative-care | 70 | 100% | 98% | 97% | — | PASS |
| understanding-fertility-and-cancer | 70 | 100% | 97% | 97% | — | PASS |
| cancer-council-booklet-lung-cancer | 187 | 100% | 98% | 97% | — | PASS |
| cancer-council-booklet-understanding-nut | 137 | 100% | 99% | 97% | — | PASS |
| cancer-council-booklet-cervical-cancer | 239 | 100% | 99% | 97% | — | PASS |
| cancer-council-booklet-colorectal-cancer | 94 | 100% | 99% | 97% | — | PASS |
| understanding-sexuality-intimacy-and-can | 189 | 100% | 98% | 98% | — | PASS |
| talking-to-kids-about-cancer-cancer-coun | 185 | 100% | 99% | 98% | — | PASS |
| cancer-council-booklet-skin-cancer | 83 | 100% | 98% | 98% | — | PASS |

## Flagged Issues

### LLM-as-Judge Flags (19 total)

- **cancer-and-your-finances-cancer-council-booklet** [PARTIAL] Key questions: "The way that cancer affects your income will depend on your ..."
  - Reason: The content is accurate but appears to be truncated mid-sentence at 'Leave – Talk with your employer
- **cancer-and-your-finances-cancer-council-booklet** [PARTIAL] Reducing debts and expenses: "People who need to travel away from home for treatment may h..."
  - Reason: The content is accurate but truncated at 'need to travel a significant' - the original document cont
- **cancer-and-your-finances-cancer-council-booklet** [PARTIAL] Reducing debts and expenses: "The Australian Government's Continence Aids Payment Scheme (..."
  - Reason: The content is accurate but truncated at 'on 1800 33' - the original document continues with the com
- **cancer-and-your-finances-cancer-council-booklet** [PARTIAL] Reducing debts and expenses: "Councils can charge interest on the amount you owe if you ha..."
  - Reason: Content is accurate but appears to be truncated at the end - the last bullet point reads 'defer part
- **cancer-and-your-finances-cancer-council-booklet** [PARTIAL] Finding other income: "People accessing super early because of a terminal illness m..."
  - Reason: Content is accurate but appears to be truncated at the end - the final sentence ends with 'Insurance
- **cancer-care-and-your-rights-cancer-council-booklet** [NOT_SUPPORTED] Key questions about your health care rights: "These responsibilities relate to practical issues, including..."
  - Reason: The heading 'Key questions about your health care rights > Being considerate' is incorrect. This con
- **cancer-care-and-your-rights-cancer-council-booklet** [PARTIAL] Key questions about your health care rights: "Knowing your rights and what you can reasonably expect from ..."
  - Reason: The content is mostly accurate but appears to be truncated mid-sentence ('Working in p' is incomplet
- **cancer-care-and-your-rights-cancer-council-booklet** [PARTIAL] Glossary: "health service: An organisation that provides a health servi..."
  - Reason: The glossary definitions are accurate and supported by the source, but the content is truncated. The
- **cancer-care-and-your-rights-cancer-council-booklet** [PARTIAL] Making treatment decisions: "In rural areas, your GP may refer you to a local specialist ..."
  - Reason: The content is mostly accurate and supported by the source document, but it is truncated at the end.
- **cancer-care-and-your-rights-cancer-council-booklet** [PARTIAL] Making treatment decisions: "It is important that you feel comfortable and confident with..."
  - Reason: The content is mostly accurate but appears to be truncated mid-sentence at 'another spe' (should be 
- **cancer-care-and-your-rights-cancer-council-booklet** [PARTIAL] Your health care team: "Doctors, nurses and other health professionals offer a range..."
  - Reason: The content is accurate but truncated mid-sentence at 'Other members of your tre' (should continue w
- **cancer-council-booklet-bladder-cancer** [PARTIAL] Urinary diversion: "If you have surgery to remove the bladder (radical cystectom..."
  - Reason: The content is mostly accurate but appears to be cut off mid-sentence at 'creates a pouch from your 
- **cancer-council-booklet-bladder-cancer** [PARTIAL] Muscle-invasive bladder cancer treatment: "nerve damage to the penis: A cystectomy can often damage ner..."
  - Reason: The content is mostly accurate regarding nerve damage and treatment options for erectile dysfunction
- **cancer-council-booklet-bladder-cancer** [PARTIAL] Diagnosis: "The tests described in this chapter help show whether you ha..."
  - Reason: The claim is cut off mid-sentence and incomplete. The content about TNM staging and superficial blad
- **cancer-council-booklet-brain-cancer** [PARTIAL] Wearing an immobilisation mask: "You'll need to wear an immobilisation mask during radiation ..."
  - Reason: The content is accurate but incomplete. The claim ends mid-sentence with 'The team may suggest that 
- **cancer-council-booklet-brain-cancer** [PARTIAL] Diagnosis: "Your doctor will usually recommend an MRI (magnetic resonanc..."
  - Reason: The content is accurate but appears to be truncated mid-sentence ('You will then lie on an exa'). Th
- **cancer-council-booklet-brain-cancer** [PARTIAL] Health professionals you may see: "If a tumour is diagnosed, the specialist will consider your ..."
  - Reason: The content is accurate but truncated mid-word ('neu'). The source document continues with 'neuropsy
- **cancer-council-booklet-brain-cancer** [PARTIAL] Common tumour symptoms: "The symptoms you experience will depend on where the tumour ..."
  - Reason: The content is accurate but truncated mid-sentence ('lo'). The source document contains additional s
- **cancer-council-booklet-breast-cancer** [PARTIAL] Key questions: "Breast cancer is the abnormal growth of cells in the breast...."
  - Reason: The content is accurate but incomplete. The extracted text ends mid-sentence with 'About 5% of cance

## Methodology

### Technique 1: Word-Overlap Check
Compares extracted JSON sentences against PyPDF2-extracted text using keyword matching (stopwords removed). A sentence is considered grounded if 65%+ of its key words appear in the PDF text. Coverage measures the reverse: what fraction of PDF sentences are captured in the extraction.

### Technique 2: Keyword Verification
Checks that extracted medical keywords actually appear in the source document or extracted content. Uses fuzzy matching for hyphenated terms (e.g., PD-1 vs PD1).

### Technique 3: LLM-as-Judge (Full PDF)
Sends the actual PDF document (base64) to Claude Haiku 4.5 via AWS Bedrock, along with batches of extracted claims. Claude evaluates each claim as SUPPORTED, PARTIAL, or NOT_SUPPORTED by reading the real document layout. Falls back to text-based evaluation for PDFs exceeding 4.5 MB.

LLM validation was run on 5/33 documents. Mode(s): pdf_native. Total LLM cost: $1.1131.

## Cost Summary

| Item | Value |
|------|-------|
| LLM-validated documents | 5 |
| Total LLM judge cost | $1.1131 |
| Model | Claude Haiku 4.5 (Bedrock) |
