# Guarded visual fusion candidate
Explicit fusion_strategy=guarded_rrf with include_text_search retains the first two CLIP results and fills later ranks from existing text+visual RRF. It is a conservative candidate, not a guarantee of no regression beyond rank two. The same 20-chart real audit compares all ranks and Recall@3; no default promotion.
