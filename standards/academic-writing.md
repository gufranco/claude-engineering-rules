# Academic Writing

## Scope

Loaded on demand when a task writes or edits a research paper, a LaTeX manuscript, a bibliography, or a submission to arXiv or a conference system. Triggers live in [`../rules/index.yml`](../rules/index.yml). Figures and tables follow [`figures.md`](figures.md). Sentence-level rules come from [`writing-precision.md`](writing-precision.md) and [`anti-slop.md`](anti-slop.md), which apply here unchanged.

## Core Rule

A paper is written for a reader who has not seen the work. The contribution must be findable in seconds, every claim must rest on evidence in the paper, and every citation must point at a real, correct source.

## Claims

- State the main contribution in two or three plain sentences. Put them in the abstract and the introduction, and echo them where the evidence lands. A reader must never infer the contribution.
- Most experiments support the main claims: several datasets or settings, and every baseline a reviewer would ask for. Interesting side findings go after the core evidence or into the appendix.
- Claim no more than the evidence shows. When unsure, narrow the claim and state its conditions. A modest, exact claim beats a broad one a reviewer can break.
- Give the section that carries the contribution its full length. A short method section signals that little was done.
- Attribute every claimed consensus. A sentence saying the field assumes or believes something cites the work that shows it, or is rewritten as the paper's own claim.
- Never describe the contribution with words of praise such as novel, critical or groundbreaking. Say what is new and let the reader judge.
- Introduce at most one new term, the name of the method or artifact. Every other concept uses the field's existing name.

## Structure

- Keep the introduction at the level of problem, motivation and contribution. Data versions, tool choices and hyperparameters belong in the method section.
- Place related work just before the conclusion by default, so the introduction flows straight into the method. Move it forward only when the method cannot be followed without it.
- Keep the abstract to about 15 lines in single-column format. Shorter is better.
- Title sections in one to four words. Use no subsubsections; a summarizing sentence opens the section text instead.
- Prefer a specific section title over a generic one: a question or a finding, such as "Where is the signal?", instead of "Analysis".
- A section either has no subsections or at least two.
- Body paragraphs run about 5 to 8 lines, citations excluded, and make one point a reader can summarize in a sentence. Split longer ones. Merge anything under 3 lines into a neighbour.
- The conclusion adds interpretation, implications or open questions the abstract does not have. A conclusion that paraphrases the abstract is filler. "Conclusion and Discussion" invites the right content.
- Show failure cases, especially for generation and vision-language work, in the appendix when space is short.

## Citations

- Use `\citet` when the citation is a grammatical part of the sentence and `\citep` when it is not. Test: delete the citation; if the sentence still parses, it was `\citep`.
- List several citations in one bracket in chronological order.
- Cite the most relevant source for each statement, and check that a method name shared by two papers points at the right one.
- Leave a space between text and every citation.
- Title related-work topics with `\paragraph{}`, not subsections. Two or three solid paragraphs usually suffice; four is the ceiling.
- Spread citations evenly. Twelve citations in one paragraph and none in the next suggests one part of the literature was read and the rest skipped.

## Bibliography

- Every entry names a real paper with the correct title, authors, venue and year. Verify each entry against the paper's own page before submission. An entry produced by a language model is unverified until checked, per [`../rules/relay-not-source.md`](../rules/relay-not-source.md).
- Use the published version when one exists, not the arXiv preprint.
- Conference papers are `@inproceedings`; arXiv preprints are `@article`.
- Abbreviate conference names, such as CVPR or ICML, and drop page and volume fields.
- Start from Google Scholar's BibTeX, which is closest to this format, then normalize. arXiv and Semantic Scholar exports vary.
- Remove duplicate entries. Duplicates appear more often than expected when several authors add references.
- Color citation links in a soft blue, never red, pink or light green.

## Notation And Numbers

- Expand every abbreviation at first use, per [`writing-precision.md`](writing-precision.md) "Abbreviations", unless it is the cited name of a specific prior work.
- Report results at the precision the evidence supports, usually one decimal: 81.2, not 81.23.
- Pick one style and hold it: numbers in math mode or not, italic "e.g." or not, one dash length, one spelling of every model name.
- Use one tense per section, normally simple present.

## LaTeX Project

- Keep one `main.tex` at the root, with no section files, so a project-wide search finds every sentence. Older versions live outside the project.
- Define the method name, and its short form, as macros, since names change late.
- Delete unused figures, `.bib` files and old drafts before sharing the project.
- Remove every LaTeX comment and stale file before an arXiv upload. arXiv publishes the full source.

## Appendix

- The appendix meets every rule above. It is read by reviewers who check details.
- Open the appendix with `\section*{Appendix}` and add a table of contents when it runs past five pages.
- Every appendix section has text; a section holding only a table or plot is incomplete.
- Avoid pages holding one small figure and wide whitespace. A `\newpage` at section boundaries stops figure moves from cascading, unless the page before it would end up mostly blank.

## Submission

- Fill the page limit exactly, not a line under, not a line over.
- Remove widows: a single line of a paragraph alone at the top of a page, and paragraph endings of one to three words.
- Place each figure and table next to the text that discusses it.
- Recheck spelling and grammar in captions and the appendix after the last edit, not only in the body.
- Sync the abstract on the submission site and on arXiv with the PDF, and strip LaTeX commands from both.
- Remove reviewer and author comments from the PDF.
- Upload a complete version well before the deadline, then improve it.

## Review Passes

Before submission, run the full manuscript through a review pass against this standard, item by item, and a separate pass that lists only grammar, punctuation, typos and inconsistencies. Run each pass with two or more different models, and rerun the strongest one in a fresh session, since each run surfaces new problems. Take suggestions, never whole paragraphs; every change is the author's decision.

## Forbidden Patterns

| Pattern | Reason |
|---|---|
| A contribution the reader must infer | Most readers stop at the abstract |
| A claim broader than the experiments | Reviewers break it |
| "Novel", "critical", "groundbreaking" about one's own work | Praise is the reader's call |
| A bibliography entry never checked against the paper | Fabricated or wrong references are a serious credibility failure |
| `\citep` where the citation is the sentence subject | Renders as broken grammar |
| A conclusion that repeats the abstract | Adds nothing |
| A section with exactly one subsection | The subsection heading is noise |
| LaTeX comments left in an arXiv upload | Published to everyone |

## Cross-References

- [`figures.md`](figures.md): figures, tables and captions.
- [`writing-precision.md`](writing-precision.md): sentence-level precision.
- [`anti-slop.md`](anti-slop.md): generated-prose tells.
- [`../rules/relay-not-source.md`](../rules/relay-not-source.md): verify a reference at its source.
