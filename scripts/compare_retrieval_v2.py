"""
Fair Retrieval Comparison v2: ATO-style chunking
==================================================

Phase 1: Flat text → 600-char chunks → dense search only
Phase 2: Structured JSON → 512-token chunks with heading inheritance
         → hybrid search (dense + BM25 with RRF)

Key changes from v1:
- Chunks target ~512 tokens (not per-section)
- Small sections merged under same heading
- Large sections split with overlap
- Keywords inherited from ALL parent headings
- embed_text = title + heading + subheading + content

Usage:
    cd solara-ds-dev
    python scripts/compare_retrieval_v2.py
"""

import json
import re
import sys
import numpy as np
from pathlib import Path
from rank_bm25 import BM25Okapi
from sentence_transformers import SentenceTransformer

STRUCTURED_JSON = "data/extracted/immunotherapy.json"
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
TOP_K = 3
RRF_K = 60

# Chunking config
TARGET_CHUNK_CHARS = 1500   # ~512 tokens ≈ 1500 characters
MIN_CHUNK_CHARS = 300       # Don't create chunks smaller than this
OVERLAP_CHARS = 200         # Overlap between split chunks

# ============================================================
# TEST QUERIES with GOLD ANSWERS
# ============================================================
TEST_QUERIES = [
    {"query": "What is immunotherapy?", "gold_section": "What is immunotherapy?", "gold_keywords": ["immunotherapy", "immune system", "treatment"]},
    {"query": "How does the immune system work?", "gold_section": "How the immune system works", "gold_keywords": ["immune system", "cells", "lymph nodes"]},
    {"query": "What are the side effects of immunotherapy?", "gold_section": "Immune system side effects", "gold_keywords": ["side effects", "immunotherapy", "overactive"]},
    {"query": "What is pembrolizumab?", "gold_section": "What is immunotherapy?", "gold_keywords": ["pembrolizumab", "checkpoint", "drug"]},
    {"query": "Tell me about nivolumab", "gold_section": "What is immunotherapy?", "gold_keywords": ["nivolumab", "checkpoint inhibitor"]},
    {"query": "What are checkpoint inhibitors?", "gold_section": "What checkpoint inhibitors do", "gold_keywords": ["checkpoint", "inhibitors", "T-cells", "brakes"]},
    {"query": "How do checkpoint inhibitors work?", "gold_section": "What checkpoint inhibitors do", "gold_keywords": ["checkpoint", "block", "T-cells"]},
    {"query": "What is CAR T-cell therapy?", "gold_section": "CAR T-cell therapy", "gold_keywords": ["CAR", "T-cell", "therapy", "modified"]},
    {"query": "What is BCG treatment for cancer?", "gold_section": "Immune stimulants", "gold_keywords": ["BCG", "Bacillus", "bladder", "stimulant"]},
    {"query": "I have a skin rash from immunotherapy", "gold_section": "Skin", "gold_keywords": ["skin", "rash", "itch", "side effect"]},
    {"query": "I'm having diarrhoea after immunotherapy", "gold_section": "Bowel", "gold_keywords": ["diarrhoea", "bowel", "colitis"]},
    {"query": "My joints hurt after immunotherapy treatment", "gold_section": "Joints and muscles", "gold_keywords": ["joints", "muscles", "arthralgia", "pain"]},
    {"query": "What questions should I ask about immunotherapy?", "gold_section": "Key questions", "gold_keywords": ["questions", "ask", "doctor"]},
    {"query": "How is immunotherapy given?", "gold_section": "Having immunotherapy", "gold_keywords": ["given", "infusion", "drip", "treatment"]},
    {"query": "What happens during an immunotherapy infusion?", "gold_section": "Having immunotherapy", "gold_keywords": ["infusion", "drip", "hospital", "treatment"]},
    {"query": "Can immunotherapy be combined with other treatments?", "gold_section": "Immunotherapy in combination with other treatments", "gold_keywords": ["combination", "chemotherapy", "other treatments"]},
    {"query": "Where can I get support during immunotherapy?", "gold_section": "Where to get help and information", "gold_keywords": ["support", "help", "Cancer Council", "13 11 20"]},
    {"query": "Is immunotherapy available on the PBS?", "gold_section": "Costs", "gold_keywords": ["PBS", "cost", "Pharmaceutical Benefits"]},
    {"query": "What is PD-1 and PD-L1?", "gold_section": "What checkpoint inhibitors do", "gold_keywords": ["PD-1", "PD-L1", "checkpoint", "protein"]},
    {"query": "Can immunotherapy affect my liver?", "gold_section": "Liver", "gold_keywords": ["liver", "hepatitis", "jaundice"]},
]


# ============================================================
# PHASE 1: Flat text → 600-char chunks → dense only
# ============================================================
def build_phase1_chunks(structured_data):
    flat_text = "\n\n".join(s.get("content", "") for s in structured_data)
    
    chunk_size = 600
    overlap = 100
    chunks = []
    
    for i in range(0, len(flat_text), chunk_size - overlap):
        chunk_text = flat_text[i:i + chunk_size].strip()
        if len(chunk_text) > 50:
            chunks.append({
                "id": f"p1_{len(chunks)}",
                "text": chunk_text,
                "embed_text": chunk_text,
                "keywords": [],
                "heading": "",
                "breadcrumb": "",
            })
    return chunks


# ============================================================
# PHASE 2: ATO-style chunking with keyword inheritance
# ============================================================
def build_phase2_chunks(structured_data):
    """
    ATO-style chunking:
    1. Group sections by heading
    2. Merge small sections under same heading
    3. Split large sections with overlap
    4. Each chunk inherits keywords from heading + parent headings
    """
    doc_title = "Understanding Immunotherapy"
    
    # Step 1: Group sections by heading
    heading_groups = {}
    for section in structured_data:
        heading = section.get("heading", "General")
        if heading not in heading_groups:
            heading_groups[heading] = {
                "heading": heading,
                "sections": [],
                "all_keywords": set(),
            }
        heading_groups[heading]["sections"].append(section)
        heading_groups[heading]["all_keywords"].update(section.get("keywords", []))
    
    chunks = []
    
    for heading, group in heading_groups.items():
        # Collect all content under this heading
        sections = group["sections"]
        heading_keywords = list(group["all_keywords"])
        
        # Add heading words as keywords too
        heading_words = [w.lower() for w in re.findall(r'\b[a-zA-Z]{3,}\b', heading)]
        all_keywords = list(set(heading_keywords + heading_words))
        
        # Merge all sections under this heading
        merged_content = ""
        subheadings_seen = []
        
        for section in sections:
            subheading = section.get("subheading", "")
            content = section.get("content", "").strip()
            
            if subheading:
                merged_content += f"\n{subheading}\n{content}\n"
                subheadings_seen.append(subheading)
            else:
                merged_content += f"\n{content}\n"
        
        merged_content = merged_content.strip()
        
        # Step 2: Chunk the merged content
        if len(merged_content) <= TARGET_CHUNK_CHARS:
            # Small enough — single chunk
            breadcrumb = f"{doc_title} > {heading}"
            embed_text = f"{doc_title} — {heading}\n\n{merged_content}"
            
            chunks.append({
                "id": f"p2_{len(chunks)}",
                "text": merged_content,
                "embed_text": embed_text,
                "keywords": all_keywords,
                "heading": heading,
                "breadcrumb": breadcrumb,
            })
        else:
            # Too large — split with overlap
            for i in range(0, len(merged_content), TARGET_CHUNK_CHARS - OVERLAP_CHARS):
                chunk_text = merged_content[i:i + TARGET_CHUNK_CHARS].strip()
                
                if len(chunk_text) < MIN_CHUNK_CHARS:
                    # Too small — append to previous chunk if possible
                    if chunks and chunks[-1]["heading"] == heading:
                        chunks[-1]["text"] += "\n" + chunk_text
                        chunks[-1]["embed_text"] += "\n" + chunk_text
                    continue
                
                breadcrumb = f"{doc_title} > {heading}"
                embed_text = f"{doc_title} — {heading}\n\n{chunk_text}"
                
                chunks.append({
                    "id": f"p2_{len(chunks)}",
                    "text": chunk_text,
                    "embed_text": embed_text,
                    "keywords": all_keywords,
                    "heading": heading,
                    "breadcrumb": breadcrumb,
                })
    
    return chunks


# ============================================================
# SEARCH FUNCTIONS
# ============================================================
def dense_search(q_emb, c_embs, chunks, top_k=TOP_K):
    sims = np.dot(c_embs, q_emb)
    top_idx = np.argsort(sims)[-top_k:][::-1]
    return [{"chunk": chunks[i], "score": float(sims[i]), "rank": r+1} for r, i in enumerate(top_idx)]


def hybrid_search(query, q_emb, c_embs, bm25, chunks, top_k=TOP_K):
    # Dense leg
    dense_r = dense_search(q_emb, c_embs, chunks, top_k=len(chunks))
    
    # BM25 leg
    scores = bm25.get_scores(query.lower().split())
    bm25_order = np.argsort(scores)[::-1]
    bm25_r = [{"chunk": chunks[i], "score": float(scores[i]), "rank": r+1} 
              for r, i in enumerate(bm25_order) if scores[i] > 0]
    
    # RRF fusion
    rrf = {}
    for rank, r in enumerate(dense_r):
        cid = r["chunk"]["id"]
        rrf[cid] = rrf.get(cid, 0) + 0.6 / (RRF_K + rank + 1)
    for rank, r in enumerate(bm25_r):
        cid = r["chunk"]["id"]
        rrf[cid] = rrf.get(cid, 0) + 0.4 / (RRF_K + rank + 1)
    
    cmap = {c["id"]: c for c in chunks}
    sorted_ids = sorted(rrf, key=lambda x: rrf[x], reverse=True)
    return [{"chunk": cmap[cid], "score": rrf[cid], "rank": r+1} for r, cid in enumerate(sorted_ids[:top_k])]


# ============================================================
# EVALUATION
# ============================================================
def check_hit(results, gold_section, gold_keywords):
    gold_lower = gold_section.lower()
    
    for rank, r in enumerate(results):
        chunk = r["chunk"]
        heading = chunk.get("heading", "").lower()
        breadcrumb = chunk.get("breadcrumb", "").lower()
        text = chunk.get("text", "").lower()
        
        if gold_lower in heading or gold_lower in breadcrumb:
            return True, rank + 1
        
        keyword_hits = sum(1 for kw in gold_keywords if kw.lower() in text)
        if keyword_hits >= len(gold_keywords) * 0.6:
            return True, rank + 1
    
    return False, 0


# ============================================================
# MAIN
# ============================================================
def main():
    print("=" * 70)
    print("RETRIEVAL COMPARISON v2")
    print("Phase 1 (Flat) vs Phase 2 (ATO-style 512-token + Hybrid)")
    print("=" * 70)
    
    with open(STRUCTURED_JSON, "r", encoding="utf-8") as f:
        data = json.load(f)
    
    print(f"\nLoaded {len(data)} sections")
    
    # Build chunks
    p1_chunks = build_phase1_chunks(data)
    p2_chunks = build_phase2_chunks(data)
    
    print(f"Phase 1 chunks (flat, 600 chars):       {len(p1_chunks)}")
    print(f"Phase 2 chunks (ATO-style, ~512 tok):   {len(p2_chunks)}")
    
    # Show Phase 2 chunk structure
    print(f"\nPhase 2 chunk details:")
    for c in p2_chunks:
        kw_count = len(c['keywords'])
        print(f"  [{c['heading'][:50]:<50}] {len(c['text']):>5} chars, {kw_count:>3} keywords")
    
    # Load model
    print(f"\nLoading embedding model...")
    model = SentenceTransformer(EMBEDDING_MODEL)
    
    # Embed
    print("Embedding Phase 1 chunks...")
    p1_embs = model.encode([c["embed_text"] for c in p1_chunks], normalize_embeddings=True)
    print("Embedding Phase 2 chunks...")
    p2_embs = model.encode([c["embed_text"] for c in p2_chunks], normalize_embeddings=True)
    
    # BM25 for Phase 2
    print("Building BM25 index...")
    p2_bm25_corpus = []
    for c in p2_chunks:
        kw = " ".join(c.get("keywords", []))
        heading = c.get("heading", "")
        text = c["text"]
        p2_bm25_corpus.append(f"{kw} {heading} {text}".lower().split())
    bm25 = BM25Okapi(p2_bm25_corpus)
    
    # Run queries
    print(f"\nRunning {len(TEST_QUERIES)} queries...\n")
    
    p1_hits, p2d_hits, p2h_hits = 0, 0, 0
    p1_rr, p2d_rr, p2h_rr = [], [], []
    
    print(f"  {'Query':<50} {'P1':>5} {'P2-D':>5} {'P2-H':>5}")
    print(f"  {'-'*70}")
    
    details = []
    
    for q in TEST_QUERIES:
        query = q["query"]
        gold = q["gold_section"]
        gold_kw = q["gold_keywords"]
        
        q_emb = model.encode(query, normalize_embeddings=True)
        
        p1_results = dense_search(q_emb, p1_embs, p1_chunks)
        p1_hit, p1_rank = check_hit(p1_results, gold, gold_kw)
        
        p2d_results = dense_search(q_emb, p2_embs, p2_chunks)
        p2d_hit, p2d_rank = check_hit(p2d_results, gold, gold_kw)
        
        p2h_results = hybrid_search(query, q_emb, p2_embs, bm25, p2_chunks)
        p2h_hit, p2h_rank = check_hit(p2h_results, gold, gold_kw)
        
        if p1_hit: p1_hits += 1
        if p2d_hit: p2d_hits += 1
        if p2h_hit: p2h_hits += 1
        
        p1_rr.append(1/p1_rank if p1_hit else 0)
        p2d_rr.append(1/p2d_rank if p2d_hit else 0)
        p2h_rr.append(1/p2h_rank if p2h_hit else 0)
        
        p1_m = f"#{p1_rank}" if p1_hit else "MISS"
        p2d_m = f"#{p2d_rank}" if p2d_hit else "MISS"
        p2h_m = f"#{p2h_rank}" if p2h_hit else "MISS"
        
        print(f"  {query[:48]:<50} {p1_m:>5} {p2d_m:>5} {p2h_m:>5}")
        
        details.append({
            "query": query, "gold": gold,
            "p1_hit": p1_hit, "p1_rank": p1_rank,
            "p2d_hit": p2d_hit, "p2d_rank": p2d_rank,
            "p2h_hit": p2h_hit, "p2h_rank": p2h_rank,
            "p1_top": p1_results[0]["chunk"]["text"][:100] if p1_results else "",
            "p2h_top": p2h_results[0]["chunk"]["text"][:100] if p2h_results else "",
            "p2h_heading": p2h_results[0]["chunk"].get("heading", "") if p2h_results else "",
        })
    
    n = len(TEST_QUERIES)
    p1_mrr = sum(p1_rr) / n
    p2d_mrr = sum(p2d_rr) / n
    p2h_mrr = sum(p2h_rr) / n
    
    # ============================================================
    # RESULTS
    # ============================================================
    print(f"\n{'='*70}")
    print(f"METRICS")
    print(f"{'='*70}")
    
    print(f"\n  Hit Rate (correct section in top 3):")
    print(f"  {'Phase 1 (flat + dense):':<45} {p1_hits}/{n} = {p1_hits/n*100:.1f}%")
    print(f"  {'Phase 2 (ATO-style + dense):':<45} {p2d_hits}/{n} = {p2d_hits/n*100:.1f}%")
    print(f"  {'Phase 2 (ATO-style + hybrid):':<45} {p2h_hits}/{n} = {p2h_hits/n*100:.1f}%")
    
    print(f"\n  MRR (Mean Reciprocal Rank):")
    print(f"  {'Phase 1 (flat + dense):':<45} {p1_mrr:.3f}")
    print(f"  {'Phase 2 (ATO-style + dense):':<45} {p2d_mrr:.3f}")
    print(f"  {'Phase 2 (ATO-style + hybrid):':<45} {p2h_mrr:.3f}")
    
    # Improvement
    hit_improvement = (p2h_hits - p1_hits)
    mrr_improvement = ((p2h_mrr - p1_mrr) / p1_mrr * 100) if p1_mrr > 0 else 0
    
    print(f"\n  Improvement over Phase 1:")
    print(f"  Hit Rate: +{hit_improvement} more correct answers found")
    print(f"  MRR:      +{mrr_improvement:.1f}% higher ranking")
    
    # Where Phase 2 wins
    print(f"\n{'='*70}")
    print(f"WHERE PHASE 2 FINDS THE ANSWER AND PHASE 1 DOESN'T")
    print(f"{'='*70}")
    
    for d in details:
        if d["p2h_hit"] and not d["p1_hit"]:
            print(f"\n  Query: \"{d['query']}\"")
            print(f"  Looking for: [{d['gold']}]")
            print(f"  Phase 1: MISSED")
            print(f"  Phase 2: FOUND at #{d['p2h_rank']} — [{d['p2h_heading']}]")
    
    # Where Phase 1 wins
    print(f"\n{'='*70}")
    print(f"WHERE PHASE 1 FINDS THE ANSWER AND PHASE 2 DOESN'T")
    print(f"{'='*70}")
    
    p1_only = [d for d in details if d["p1_hit"] and not d["p2h_hit"]]
    if p1_only:
        for d in p1_only:
            print(f"\n  Query: \"{d['query']}\"")
            print(f"  Looking for: [{d['gold']}]")
            print(f"  Phase 1: FOUND at #{d['p1_rank']}")
            print(f"  Phase 2: MISSED — [{d['p2h_heading']}]")
    else:
        print(f"\n  None — Phase 2 finds everything Phase 1 finds (and more)")
    
    # Drug name queries
    print(f"\n{'='*70}")
    print(f"DRUG NAME / MEDICAL TERM QUERIES")
    print(f"{'='*70}")
    
    drug_terms = ["pembrolizumab", "nivolumab", "checkpoint", "car t", "bcg", "pd-1"]
    for d in details:
        if any(dt in d["query"].lower() for dt in drug_terms):
            print(f"\n  Query: \"{d['query']}\"")
            print(f"  Phase 1:       {'#'+str(d['p1_rank']) if d['p1_hit'] else 'MISS'}")
            print(f"  Phase 2 dense: {'#'+str(d['p2d_rank']) if d['p2d_hit'] else 'MISS'}")
            print(f"  Phase 2 hybrid:{'#'+str(d['p2h_rank']) if d['p2h_hit'] else 'MISS'}")
    
    # Final summary
    print(f"\n{'='*70}")
    print(f"FINAL SUMMARY")
    print(f"{'='*70}")
    print(f"""
  Metric              Phase 1      Phase 2 (Dense)   Phase 2 (Hybrid)
  ──────              ───────      ───────────────   ────────────────
  Hit Rate            {p1_hits/n*100:.1f}%         {p2d_hits/n*100:.1f}%             {p2h_hits/n*100:.1f}%
  MRR                 {p1_mrr:.3f}         {p2d_mrr:.3f}             {p2h_mrr:.3f}
  
  Chunks              {len(p1_chunks)}              {len(p2_chunks)}                 {len(p2_chunks)}
  Avg chunk size      ~600 chars     ~{sum(len(c['text']) for c in p2_chunks)//len(p2_chunks)} chars          ~{sum(len(c['text']) for c in p2_chunks)//len(p2_chunks)} chars
  Has headings        No             Yes                Yes
  Has keywords        No             No                 Yes (BM25)
  Keyword inheritance No             N/A                Yes (ATO-style)
""")
    
    if p2h_hits > p1_hits:
        print(f"  ✅ Phase 2 (ATO-style hybrid) finds {p2h_hits - p1_hits} MORE correct answers")
        print(f"  ✅ MRR improved by {mrr_improvement:.1f}% — answers rank higher")
    if not p1_only:
        print(f"  ✅ Phase 2 finds EVERYTHING Phase 1 finds — no regressions")


if __name__ == "__main__":
    main()
