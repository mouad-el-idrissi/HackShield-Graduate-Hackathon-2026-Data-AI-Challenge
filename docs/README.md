# `docs/` - report and documentation

| File | Content |
|---|---|
| [`VeriClaim_Report_MandMs.pdf`](VeriClaim_Report_MandMs.pdf) | **Project report** (10 pages, same file as the copy at the repository root): team, description, architecture, datasets, technologies, changes to the starter project, test protocol, results and metrics, examples of correct predictions, errors and false positives, fraud performance, decision accuracy and human review rate, processing time, cost, limitations, challenges and future improvements. |
| `report/report.tex` | LaTeX source of the report. |
| [`presentation/VeriClaim_Presentation_MandMs.pptx`](presentation/VeriClaim_Presentation_MandMs.pptx) | **Presentation of the defense** (12 slides, PowerPoint, with speaker notes in French). Download it with the download button on the file page. |
| [`presentation/VeriClaim_Presentation_MandMs.pdf`](presentation/VeriClaim_Presentation_MandMs.pdf) | The same presentation in PDF, readable directly on GitHub. |
| [`STARTER_README.md`](STARTER_README.md) | The organizers' original README, kept for reference (the root README now documents the solution). |

Rebuild the PDF (requires a LaTeX distribution):

```bash
cd docs/report
pdflatex report.tex && pdflatex report.tex
```
