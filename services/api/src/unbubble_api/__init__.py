"""The public read API.

Hard rule (docs/legal.md 2.2): nothing in this package may import
``unbubble_core.models.content.ArticleContent`` or otherwise reach the analysis
store. There is no code path from here to full article text, and a test in
``services/api/tests`` enforces that mechanically rather than by convention.
"""

__version__ = "0.1.0"
