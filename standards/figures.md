# Figures

## Scope

Loaded on demand when a task produces a figure or a table for a paper, a report, slides or any PDF: a matplotlib plot, a pipeline diagram, a teaser figure, a results table. Triggers live in [`../rules/index.yml`](../rules/index.yml).

Mermaid stays the format for diagrams inside Markdown, chat and pull requests, per [`tone-and-writing.md`](tone-and-writing.md). A figure that ends up inside a PDF is drawn as a vector figure under this standard.

## Core Rule

A reader must get the claim from the figure and its caption alone, without the body text. Every rule below serves that, and every one is checked on the rendered PDF, never on the source.

## Type

- Set all figure text in Arial or Helvetica. A serif face in a figure is allowed only when chosen on purpose and named in the change.
- Size figure text close to the caption size at the size the figure is printed. Slightly larger is fine; smaller is the most common defect. Judge it in the compiled document at 100 percent zoom.
- Never bold whole classes of text in a diagram, such as every box label. Bold at most a word that must stand out.
- Embed every font. matplotlib defaults to Type 3 fonts, `pdf.fonttype: 3`, which many venues reject; set it to 42.

## Export

- Export plots and diagrams as vector PDF. A PNG or JPG plot blurs on zoom and loses selectable text.
- Photos, rendered samples and screenshots are raster by nature. Embed them inside a vector figure and pass `--allow-raster` to the check for that file only.
- Crop the page to the ink. matplotlib needs `savefig.bbox: tight` and a small `savefig.pad_inches`, since the default pad is 0.1 in. Any other PDF goes through `pdfcrop out.pdf out-cropped.pdf`, which ships with TeX Live.
- An HTML diagram is printed straight to PDF, never screenshotted first. A PNG wrapped in a PDF is still a raster:

```bash
chrome --headless --no-pdf-header-footer --print-to-pdf=fig.pdf fig.html
pdfcrop fig.pdf fig-cropped.pdf
```

Setting `@page { size: <w>px <h>px; margin: 0 }` in the HTML to the diagram's own size removes most of the whitespace before `pdfcrop` runs. One CSS pixel prints as 0.75 pt.

- Commit the figure source, the Python script or HTML file, next to the PDF it produces, so anyone can change a label without the original tool.

## Plots

Start every matplotlib figure from this style instead of fixing the defaults afterwards:

```python
import matplotlib.pyplot as plt

FIGURE_STYLE = {
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
    "font.family": "sans-serif",
    "font.sans-serif": ["Arial", "Helvetica", "Liberation Sans", "DejaVu Sans"],
    "font.size": 8,
    "text.color": "black",
    "axes.edgecolor": "black",
    "axes.labelcolor": "black",
    "xtick.color": "black",
    "ytick.color": "black",
    "axes.grid": True,
    "grid.linestyle": "--",
    "grid.linewidth": 0.5,
    "grid.alpha": 0.4,
    "savefig.bbox": "tight",
    "savefig.pad_inches": 0.02,
    "savefig.format": "pdf",
}

plt.rcParams.update(FIGURE_STYLE)
```

Set `font.size` to the caption size of the target document, at the figure's printed width. A 3.3 in figure placed at full column width keeps its size; one that LaTeX scales by half needs twice the size.

- Set y-axis ticks by hand to round values, such as `ax.set_yticks([30, 50, 70])`. Data-derived ticks like 30.3 and 71.1 read as careless.
- Draw line and scatter plots wider than tall. Never draw one in portrait.
- Draw bars as plain rectangles with square corners.
- Pick colours deliberately and measure them: no meaning carried by colour alone, and a palette held to the contrast and colour-vision numbers in [`print-design.md`](print-design.md).
- A heatmap uses one ordered colour scale whose ends a reader can name, with a labelled colour bar.

## Diagrams

- One figure, one idea. A first-page figure that explains the method fits in one simple drawing, not a pipeline with every component annotated.
- When the contribution is a change to an existing method, draw the old and the new side by side with the same structure, so the difference is the only thing that moves.
- Text, box borders and arrows are pure black by default. Grey is for secondary elements only, and never the darkest colour in the figure, because a grey-only drawing reads as a web page rather than a figure.
- Boxes get thin black borders. Dark fill with white text is a good way to mark the key component.
- Arrows are thin, black and sharp-headed, and roughly as long as the gap they cross. Two boxes far apart joined by a short arrow look broken.
- Text fills its box: tight on at least one axis, never floating with wide padding on all four sides.
- Separate groups with tinted background blocks instead of divider lines.
- A large framed block split across pages closes on all four sides in every fragment.
- For an HTML diagram, avoid the web look: no all-caps labels, no grey text, no grey dividers, normal capitalization.
- Before polishing one layout, put three or four candidate layouts side by side on one page and pick one. `/design variants` produces that comparison.
- Never generate a figure as an image with an image model. Draw it as code or in a drawing tool.

## Tables

- No vertical rules. Use horizontal rules at the top, under the header and at the bottom, as `booktabs` does.
- Report numbers at the precision the evidence supports, per [`writing-precision.md`](writing-precision.md) "Number precision".

## Captions

- The caption goes below the figure or table, unless the venue says otherwise.
- A key figure or table gets a caption that states what to look at and what it shows. A one-line caption under a core result is a defect.
- Set captions a size or two below the body, such as `\captionsetup{font=small}` or `footnotesize`, so a reader scanning the page tells caption from body at a glance.
- Recheck every caption after the last edit. Captions change late and are read more often than the body.

## Placement

- Every figure and table is referenced in the text at least once.
- From the experiments onward, a figure sits within half a page of its first reference. Figures 1 and 2 may lead for framing.
- A key figure gets the full width and its own row. Ablations and side analyses may share a row two at a time.
- A figure too narrow to fill its row goes in a `wrapfigure` beside text, or mid-page with text above and below, never alone at the top of a page between two empty margins.
- Side-by-side subfigures share a centre line: titles on both or neither, caption first lines aligned, and the gap between them centred on the page.
- Mix figure types across the paper: plots, diagrams, qualitative samples and tables, interleaved. Never two pages in a row without a figure or table.

## Content

- Show real examples of the data and the outputs, not only aggregate numbers. Work that generates images or video shows samples.
- Show failure cases, in the appendix when space is short. A results section with only successes is less credible.
- When the method is a few lines, show it as code, such as the PyTorch, or as pseudocode when the idea is more abstract than its implementation.

## Verification

Run the figure check on every exported PDF before claiming a figure is done:

```bash
python3 ~/.claude/tools/figure-check.py figures/*.pdf
```

| Check | Fails when |
|---|---|
| `pages` | The file has more than one page |
| `font` | A font is not embedded, is Type 3, or is a serif face not allowed with `--allow-font` |
| `raster` | The file holds a bitmap image and `--allow-raster` was not passed |
| `text` | A word's box, times `--scale`, is shorter than `--min-text-pt`, default 6 |
| `margin` | Whitespace past the ink on any side exceeds `--max-margin-pt`, default 4 |
| `blank` | The first page has no ink |

`--scale` is the factor the document applies to the figure, such as 0.5 for a figure placed at half its native width. The word box spans ascender to descender, so it approximates the point size; it is a floor check, not a typesetting measurement. Exit 0 is clean, 1 has findings, 2 means the check could not run, which counts as failed. The tool needs poppler: `brew install poppler` or `apt-get install poppler-utils`.

The check does not see layout inside the document, caption wording or colour choice. Render the compiled PDF and look at each page at 100 percent zoom for those, per [`../rules/frontend-render-gate.md`](../rules/frontend-render-gate.md).

## Forbidden Patterns

| Pattern | Reason |
|---|---|
| A plot exported as PNG or JPG | Blurs on zoom, text not selectable |
| An HTML diagram screenshotted, then wrapped in a PDF | Still a raster |
| matplotlib defaults left in place | Type 3 fonts, 10 pt text, 0.1 in padding |
| Figure text far below caption size | The most common figure defect |
| A serif face in a figure by default | Clashes with the clean look figure text needs |
| Grey as the darkest colour in a diagram | Reads as a web page |
| Auto-generated decimal ticks | Reads as careless |
| A table with vertical rules | Visual noise with no information |
| A figure never referenced in the text | The reader never learns why it is there |
| Claiming a figure is done from its source | Fonts, crop and size only show in the PDF |

## Cross-References

- [`print-design.md`](print-design.md): measured palettes and colour-blind safety.
- [`dashboard-design.md`](dashboard-design.md): which chart fits which data.
- [`academic-writing.md`](academic-writing.md): the paper the figures sit in.
- [`../rules/verification.md`](../rules/verification.md): evidence over assertion.
