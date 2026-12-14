# McMaster UGME Assessment Item Studio

A Streamlit app for drafting CAE, PIE, PPI and Clerkship Final items from UGME/MCC objectives. It uses the OpenAI API, checks every item independently, lets faculty keep, edit or regenerate items, and exports to Word or Excel. Sign-in is restricted to MedPortal accounts.

## What happens when you click Generate

1. **Objectives.** You can tick objectives in the selected curricular component (for example MF1, MF1 Cardiology or Internal Medicine Clerkship), or let the AI pick a varied, assessable set. Objective text is always copied word for word from the source file. The model never writes it.
2. **Blueprint plan.** Before any item is written, a planner gives each slot its own key concept, Bloom level and lead-in task. It also spreads Dimension of Care, Physician Activity and patient demographics across the set. For PPI it follows the over-, proportionate- and under-representation guidance.
3. **Write.** Each item is drafted against the File 02 specification for its type, the File 03 controlled vocabulary, item-writing best practice and EDI standards. The writer also gets a list of the other items in the set so it doesn't repeat them.
4. **Blind check by a separate reviewer model.**
   - For MCQs, the options are shuffled and the key is hidden. The reviewer answers the question, and any mismatch with the key, or a second option it finds defensible, stops the item from passing.
   - For CAE and PIE, the reviewer writes its own outline of the expected answer before it sees the rubric.
5. **Independent review.** The reviewer checks answer-key accuracy, clinical currency, item-writing flaws, EDI, format and mapping. It returns a File 06 decision code (PASS, REVIEW REQUIRED or REVISION REQUIRED) and a File 05 evidence record. Claims are marked "not independently verified"; it never invents a citation.
6. **Rule checks** that don't use the AI:
   - mapping labels and the three-science limit
   - multipart lead-ins and markdown or decorative formatting
   - labelled stems and explicit Canadian geography
   - stigmatizing or non-person-first terms
   - "all/none of the above", length and absolute-term cueing
   - rubric completeness and sample answers in the key
7. **Automatic revision.** Any item marked REVISION REQUIRED is rewritten using the reviewer's findings and then reviewed again. You can set 0–2 rounds.
8. **Set-level review.** Near-duplicate vignettes, repeated lead-ins, concepts or keys, Bloom and demographic spread, and blueprint spread are checked across the set. One click regenerates the redundant items.

Every result is a review-ready draft. The AI status helps with screening but does not replace SME approval.

## Using it

- **Keep:** tick the items you want, or use *Select all PASS*.
- **Regenerate:** for one item, either write what should change (the item is revised) or leave the box blank (you get a new item on the same objective). You can also regenerate every unselected item, regenerate the redundant ones, or *Add N more* distinct items.
- **Edit directly:** edit the stem, options or rubric and the mapping. The item is checked again when you save.
- **Approve one sample item first:** this optional toggle follows the File 01 sample-approval gate.
- **Export:**
  - **Word:** follows the File 02 review template for each type. CAE and PIE include the answer key. MCQs put the key at \*A. Reviewer-facing QA notes can be included under each item.
  - **Excel:** sheets for Items, QA issues, Evidence record and a Faculty evaluation record.
  - **Session JSON:** lets you pick up where you left off.

## Deploy on Streamlit Community Cloud

1. The code lives in the public repo `mattsibbald/mcmaster-assessment-studio`. Community Cloud allows one private-repo app per account, and Virtual SP already uses it.
2. In Google Cloud Console, create an OAuth 2.0 Client ID (type: Web application).
   - Authorized redirect URI: `https://<your-app>.streamlit.app/oauth2callback`
   - For local testing, also add `http://localhost:8501/oauth2callback`.
3. In Streamlit Cloud, choose New app → your repo → `app.py`. Then go to **Settings → Secrets** and paste the contents of `.streamlit/secrets.toml.example`, filled in:
   - `OPENAI_API_KEY` and `DATA_KEY`
   - `[auth]`: `redirect_uri` and a long random `cookie_secret`
   - `[auth.google]`: `client_id` and `client_secret`
4. Access works two ways:
   - The Google hint `hd = "medportal.ca"` shows MedPortal accounts first at sign-in.
   - The app itself rejects any email outside `ALLOWED_DOMAINS`. Add individual exceptions to `ALLOWED_EMAILS` if needed.
5. Optional: add `assets/logo.png` (the McMaster wordmark) and it will appear in the header bar.

**Speed.** All steps use `gpt-6-luna`, OpenAI's cheapest and fastest tier. You can change it with `MODEL` in secrets or under *Advanced*. Each set takes three sequential model calls: plan, then write, then the blind check and review side by side. All items run in parallel.
- **Fast** (the default) aims for under 30 seconds for 10 items. Items marked REVISION REQUIRED get a one-click *Auto-fix* button instead of an automatic rewrite.
- **Thorough** adds more reasoning, one automatic revision round and an AI redundancy check across the set.

## Local run

```bash
pip install -r requirements.txt
cp .streamlit/secrets.toml.example .streamlit/secrets.toml   # add your key; AUTH_DISABLED = true for local dev
streamlit run app.py
```

## Private data in a public repo

The code is public. The curriculum material (UGME objectives, MCC objectives, File 01–06 text) is not: it is shipped only as `assets/data_bundle.enc`, encrypted with a key kept in Streamlit secrets as `DATA_KEY`. The plain `data/`, `knowledge/` and source files are git-ignored. Keep the key somewhere safe; without it the bundle cannot be read or rebuilt with the same key.

To update the curriculum data, put the source files in `tools/`, then:

```bash
python tools/build_data.py
DATA_KEY="<your key>" python tools/encrypt_bundle.py
git add assets/data_bundle.enc && git commit -m "Update curriculum data" && git push
```

## Source documents

`knowledge/` holds the File 01–06 governance documents converted to text. File 02 is split into one specification per type. `data/` is built from the UGME Curriculum Database objectives (A07) and the MCC Medical Expert objectives (A08) by `python tools/build_data.py`. Run that script again whenever the spreadsheet or XML changes. Sub-component boundaries (MF1 Respirology/Intro/Cardiology, MF2–MF4 units, ProComp domains) are set by row in `tools/build_data.py`, so check them if the spreadsheet layout changes.

## Tests

`python tests/test_pipeline.py` and `python tests/test_app.py` run the full pipeline and UI with a stub model. Neither needs an API key.
