import streamlit as st
import json
import pandas as pd
import numpy as np
from pathlib import Path
from datetime import datetime

# Professional minimalist page config
st.set_page_config(
    page_title="RAG System Evaluation", 
    layout="wide",
    initial_sidebar_state="collapsed"
)

# Professional minimalist CSS
st.markdown("""
<style>
    /* Import professional fonts */
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap');
    
    /* Global styles */
    .main {
        padding-top: 2rem;
    }
    
    /* Header */
    .header {
        background: linear-gradient(135deg, #2563eb 0%, #1d4ed8 100%);
        color: white;
        padding: 2rem;
        border-radius: 12px;
        margin-bottom: 2rem;
        box-shadow: 0 4px 20px rgba(37, 99, 235, 0.15);
    }
    
    .header h1 {
        font-family: 'Inter', sans-serif;
        font-weight: 700;
        font-size: 2.5rem;
        margin: 0;
        letter-spacing: -0.02em;
    }
    
    .header p {
        font-family: 'Inter', sans-serif;
        font-weight: 400;
        font-size: 1.1rem;
        margin: 0.5rem 0 0 0;
        opacity: 0.9;
    }
    
    /* Metric cards */
    .metric-card {
        background: white;
        border: 1px solid #e5e7eb;
        border-radius: 12px;
        padding: 1.5rem;
        box-shadow: 0 1px 3px rgba(0, 0, 0, 0.1);
        transition: all 0.2s ease;
        height: 100%;
    }
    
    .metric-card:hover {
        box-shadow: 0 4px 12px rgba(0, 0, 0, 0.15);
        transform: translateY(-2px);
    }
    
    .metric-value {
        font-family: 'Inter', sans-serif;
        font-weight: 700;
        font-size: 2.5rem;
        margin: 0;
        color: #1f2937;
    }
    
    .metric-label {
        font-family: 'Inter', sans-serif;
        font-weight: 500;
        font-size: 0.9rem;
        color: #6b7280;
        margin: 0.5rem 0 0 0;
        text-transform: uppercase;
        letter-spacing: 0.05em;
    }
    
    .metric-change {
        font-family: 'Inter', sans-serif;
        font-weight: 500;
        font-size: 0.8rem;
        margin: 0.25rem 0 0 0;
    }
    
    .metric-change.positive {
        color: #059669;
    }
    
    .metric-change.neutral {
        color: #6b7280;
    }
    
    /* Section headers */
    .section-header {
        font-family: 'Inter', sans-serif;
        font-weight: 600;
        font-size: 1.5rem;
        color: #1f2937;
        margin: 2rem 0 1rem 0;
        padding-bottom: 0.5rem;
        border-bottom: 2px solid #e5e7eb;
    }
    
    /* Status badges */
    .status-badge {
        display: inline-block;
        padding: 0.25rem 0.75rem;
        border-radius: 9999px;
        font-family: 'Inter', sans-serif;
        font-weight: 500;
        font-size: 0.75rem;
        text-transform: uppercase;
        letter-spacing: 0.05em;
    }
    
    .status-valid {
        background-color: #d1fae5;
        color: #065f46;
    }
    
    .status-blocked {
        background-color: #fee2e2;
        color: #991b1b;
    }
    
    .status-high {
        background-color: #d1fae5;
        color: #065f46;
    }
    
    .status-medium {
        background-color: #fef3c7;
        color: #92400e;
    }
    
    .status-low {
        background-color: #fed7aa;
        color: #9a3412;
    }
    
    .status-no-match {
        background-color: #fee2e2;
        color: #991b1b;
    }
    
    /* Tables */
    .data-table {
        background: white;
        border-radius: 12px;
        border: 1px solid #e5e7eb;
        overflow: hidden;
        box-shadow: 0 1px 3px rgba(0, 0, 0, 0.1);
    }
    
    /* Hide streamlit default elements */
    .stApp > header {
        background-color: transparent;
    }
    
    .stApp {
        margin-top: -80px;
    }
    
    /* Custom tabs */
    .stTabs [data-baseweb="tab-list"] {
        gap: 0;
    }
    
    .stTabs [data-baseweb="tab"] {
        background-color: #f8fafc;
        border: 1px solid #e5e7eb;
        border-radius: 8px 8px 0 0;
        padding: 0.75rem 1.5rem;
        font-family: 'Inter', sans-serif;
        font-weight: 500;
        color: #6b7280;
        transition: all 0.2s ease;
    }
    
    .stTabs [aria-selected="true"] {
        background-color: white;
        color: #2563eb;
        border-bottom-color: white;
        box-shadow: 0 -2px 8px rgba(0, 0, 0, 0.1);
    }
    
    /* Remove default streamlit styling */
    .stMetric {
        background: transparent;
        border: none;
    }
    
    .stMetric > div {
        background: transparent;
        border: none;
    }
</style>
""", unsafe_allow_html=True)

# Load data
@st.cache_data
def load_evaluation_data():
    """Load all evaluation data with caching"""
    data = {
        'honest_metrics': {},
        'similarity_proof': [],
        'ragas_results': []
    }
    
    # Load honest metrics
    if Path("data/eval/honest_metrics.json").exists():
        with open("data/eval/honest_metrics.json", "r") as f:
            data['honest_metrics'] = json.load(f)
    
    # Load similarity proof
    if Path("data/eval/similarity_proof_all_queries.json").exists():
        with open("data/eval/similarity_proof_all_queries.json", "r") as f:
            data['similarity_proof'] = json.load(f)
    
    # Load RAGAS results
    for file_path in ["data/eval/ragas_results_semantic_final.json", "data/eval/ragas_results_llm_final.json"]:
        if Path(file_path).exists():
            with open(file_path, "r") as f:
                file_data = json.load(f)
                data['ragas_results'].extend(file_data.get('results', []))
    
    return data

# Load data
data = load_evaluation_data()
honest_metrics = data['honest_metrics']
similarity_proof = data['similarity_proof']
ragas_results = data['ragas_results']

# Professional Header
st.markdown(f"""
<div class="header">
    <h1>RAG System Evaluation</h1>
    <p>Document Retrieval Performance Assessment</p>
    <p style="font-size: 0.9rem; opacity: 0.8;">Generated on {datetime.now().strftime("%B %d, %Y at %I:%M %p")}</p>
</div>
""", unsafe_allow_html=True)

# Executive Summary
st.markdown('<div class="section-header" style="color: white;">Executive Summary</div>', unsafe_allow_html=True)

# Key metrics
total_queries = honest_metrics.get('total_queries', 50)
valid_responses = honest_metrics.get('valid_responses', 0)
guardrail_blocked = honest_metrics.get('guardrail_blocked', 0)
semantic_hit_rate = honest_metrics.get('semantic_hit_rate', 0)
similarity_breakdown = honest_metrics.get('similarity_breakdown', {})

# Create metric cards
col1, col2, col3, col4 = st.columns(4)

with col1:
    st.markdown(f"""
    <div class="metric-card">
        <div class="metric-value">{total_queries}</div>
        <div class="metric-label">Total Queries</div>
        <div class="metric-change neutral">Medical domain evaluation</div>
    </div>
    """, unsafe_allow_html=True)

with col2:
    st.markdown(f"""
    <div class="metric-card">
        <div class="metric-value">{semantic_hit_rate:.1%}</div>
        <div class="metric-label">Retrieval Accuracy</div>
        <div class="metric-change positive">Strong performance</div>
    </div>
    """, unsafe_allow_html=True)

with col3:
    st.markdown(f"""
    <div class="metric-card">
        <div class="metric-value">{valid_responses}</div>
        <div class="metric-label">Valid Responses</div>
        <div class="metric-change neutral">{valid_responses/total_queries:.1%} success rate</div>
    </div>
    """, unsafe_allow_html=True)

with col4:
    st.markdown(f"""
    <div class="metric-card">
        <div class="metric-value">{guardrail_blocked}</div>
        <div class="metric-label">Safety Blocked</div>
        <div class="metric-change neutral">{guardrail_blocked/total_queries:.1%} blocked</div>
    </div>
    """, unsafe_allow_html=True)

# Performance breakdown
st.markdown('<div class="section-header" style="color: white;">Performance Breakdown</div>', unsafe_allow_html=True)


if similarity_breakdown:
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        high_count = similarity_breakdown.get('high_similarity', 0)
        high_pct = (high_count / valid_responses * 100) if valid_responses > 0 else 0
        st.markdown(f"""
        <div class="metric-card">
            <div class="metric-value" style="color: #059669;">{high_count}</div>
            <div class="metric-label">High Quality</div>
            <div class="metric-change positive">≥0.8 similarity ({high_pct:.1f}%)</div>
        </div>
        """, unsafe_allow_html=True)
    
    with col2:
        medium_count = similarity_breakdown.get('medium_similarity', 0)
        medium_pct = (medium_count / valid_responses * 100) if valid_responses > 0 else 0
        st.markdown(f"""
        <div class="metric-card">
            <div class="metric-value" style="color: #d97706;">{medium_count}</div>
            <div class="metric-label">Medium Quality</div>
            <div class="metric-change neutral">≥0.6 similarity ({medium_pct:.1f}%)</div>
        </div>
        """, unsafe_allow_html=True)
    
    with col3:
        low_count = similarity_breakdown.get('low_similarity', 0)
        low_pct = (low_count / valid_responses * 100) if valid_responses > 0 else 0
        st.markdown(f"""
        <div class="metric-card">
            <div class="metric-value" style="color: #dc2626;">{low_count}</div>
            <div class="metric-label">Low Quality</div>
            <div class="metric-change neutral">≥0.4 similarity ({low_pct:.1f}%)</div>
        </div>
        """, unsafe_allow_html=True)
    
    with col4:
        no_match_count = similarity_breakdown.get('no_match', 0)
        no_match_pct = (no_match_count / valid_responses * 100) if valid_responses > 0 else 0
        st.markdown(f"""
        <div class="metric-card">
            <div class="metric-value" style="color: #991b1b;">{no_match_count}</div>
            <div class="metric-label">No Match</div>
            <div class="metric-change neutral"><0.4 similarity ({no_match_pct:.1f}%)</div>
        </div>
        """, unsafe_allow_html=True)

# RAGAS Metrics
st.markdown('<div class="section-header" style="color: white;">RAGAS Metrics</div>', unsafe_allow_html=True)


# Calculate RAGAS metrics
if ragas_results:
    # Separate semantic and LLM results
    semantic_results = [r for r in ragas_results if r.get('method') == 'semantic_similarity']
    llm_results = [r for r in ragas_results if r.get('method') in ['ragas_llm', 'ragas_mistral', 'comprehensive']]
    
    # Calculate averages
    def calculate_ragas_averages(results):
        if not results:
            return 0, 0, 0, 0
        
        faithfulness = np.mean([r.get('faithfulness', 0) for r in results])
        answer_relevancy = np.mean([r.get('answer_relevancy', 0) for r in results])
        context_precision = np.mean([r.get('context_precision', 0) for r in results])
        context_recall = np.mean([r.get('context_recall', 0) for r in results])
        
        return faithfulness, answer_relevancy, context_precision, context_recall
    
    # Calculate metrics
    semantic_faithfulness, semantic_answer_relevancy, semantic_context_precision, semantic_context_recall = calculate_ragas_averages(semantic_results)
    llm_faithfulness, llm_answer_relevancy, llm_context_precision, llm_context_recall = calculate_ragas_averages(llm_results)
    
    # Display RAGAS metrics
    col1, col2 = st.columns(2)
    
    with col1:
        st.markdown("### Semantic Similarity Evaluation")
        st.markdown(f"""
        <div class="metric-card">
            <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 1rem;">
                <div>
                    <div class="metric-value" style="font-size: 1.5rem;">{semantic_faithfulness:.3f}</div>
                    <div class="metric-label">Faithfulness</div>
                </div>
                <div>
                    <div class="metric-value" style="font-size: 1.5rem;">{semantic_answer_relevancy:.3f}</div>
                    <div class="metric-label">Answer Relevancy</div>
                </div>
                <div>
                    <div class="metric-value" style="font-size: 1.5rem;">{semantic_context_precision:.3f}</div>
                    <div class="metric-label">Context Precision</div>
                </div>
                <div>
                    <div class="metric-value" style="font-size: 1.5rem;">{semantic_context_recall:.3f}</div>
                    <div class="metric-label">Context Recall</div>
                </div>
            </div>
            <div class="metric-change neutral" style="margin-top: 1rem;">{len(semantic_results)} queries evaluated</div>
        </div>
        """, unsafe_allow_html=True)
    
    with col2:
        st.markdown("### LLM Framework Evaluation")
        st.markdown(f"""
        <div class="metric-card">
            <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 1rem;">
                <div>
                    <div class="metric-value" style="font-size: 1.5rem;">{llm_faithfulness:.3f}</div>
                    <div class="metric-label">Faithfulness</div>
                </div>
                <div>
                    <div class="metric-value" style="font-size: 1.5rem;">{llm_answer_relevancy:.3f}</div>
                    <div class="metric-label">Answer Relevancy</div>
                </div>
                <div>
                    <div class="metric-value" style="font-size: 1.5rem;">{llm_context_precision:.3f}</div>
                    <div class="metric-label">Context Precision</div>
                </div>
                <div>
                    <div class="metric-value" style="font-size: 1.5rem;">{llm_context_recall:.3f}</div>
                    <div class="metric-label">Context Recall</div>
                </div>
            </div>
            <div class="metric-change neutral" style="margin-top: 1rem;">{len(llm_results)} queries evaluated</div>
        </div>
        """, unsafe_allow_html=True)

# Query Analysis
st.markdown('<div class="section-header" style="color: white;">Query Analysis</div>', unsafe_allow_html=True)

if similarity_proof:
    # Create analysis DataFrame
    analysis_data = []
    for proof in similarity_proof:
        if proof['status'] == 'EVALUATED':
            quality = "High" if proof['best_similarity'] >= 0.8 else "Medium" if proof['best_similarity'] >= 0.6 else "Low" if proof['best_similarity'] >= 0.4 else "No Match"
            analysis_data.append({
                "Query": proof['query'],
                "Question": proof['question'][:80] + "..." if len(proof['question']) > 80 else proof['question'],
                "Expected": proof['expected'][:60] + "..." if len(proof['expected']) > 60 else proof['expected'],
                "Retrieved": proof['best_match'][:60] + "..." if len(proof['best_match']) > 60 else proof['best_match'],
                "Similarity": f"{proof['best_similarity']:.3f}",
                "Quality": quality,
                "Status": "Valid"
            })
        else:
            analysis_data.append({
                "Query": proof['query'],
                "Question": proof['question'][:80] + "..." if len(proof['question']) > 80 else proof['question'],
                "Expected": proof['expected'][:60] + "..." if len(proof['expected']) > 60 else proof['expected'],
                "Retrieved": "No documents retrieved",
                "Similarity": "N/A",
                "Quality": "Blocked",
                "Status": "Blocked"
            })
    
    if analysis_data:
        df = pd.DataFrame(analysis_data)
        
        # Filter options
        col1, col2 = st.columns(2)
        
        with col1:
            quality_filter = st.selectbox("Filter by Quality", ["All", "High", "Medium", "Low", "No Match", "Blocked"])
        
        with col2:
            show_limit = st.selectbox("Show", ["All", "10", "25", "50"])
        
        # Apply filters
        if quality_filter != "All":
            df = df[df['Quality'] == quality_filter]
        
        if show_limit != "All":
            df = df.head(int(show_limit))
        
        # Display table with custom styling
        st.markdown('<div class="data-table">', unsafe_allow_html=True)
        
        # Add quality-based styling
        def style_quality(val):
            if val == "High":
                return "background-color: #d1fae5; color: #065f46;"
            elif val == "Medium":
                return "background-color: #fef3c7; color: #92400e;"
            elif val == "Low":
                return "background-color: #fed7aa; color: #9a3412;"
            elif val == "No Match":
                return "background-color: #fee2e2; color: #991b1b;"
            elif val == "Blocked":
                return "background-color: #f3f4f6; color: #374151;"
            return ""
        
        styled_df = df.style.applymap(style_quality, subset=['Quality'])
        st.dataframe(styled_df, use_container_width=True, height=400)
        
        st.markdown('</div>', unsafe_allow_html=True)
        
        # Summary stats
        st.markdown("### 📊 Summary Statistics")
        col1, col2, col3, col4 = st.columns(4)
        
        with col1:
            st.metric("Total Queries", len(analysis_data))
        with col2:
            st.metric("Valid Responses", len([x for x in analysis_data if x['Status'] == 'Valid']))
        with col3:
            st.metric("High Quality", len([x for x in analysis_data if x['Quality'] == 'High']))
        with col4:
            st.metric("Blocked", len([x for x in analysis_data if x['Status'] == 'Blocked']))

# Download section
st.markdown('<div class="section-header" style="color: white;">Download Reports</div>', unsafe_allow_html=True)

col1, col2, col3 = st.columns(3)

with col1:
    if honest_metrics:
        honest_json = json.dumps(honest_metrics, indent=2)
        st.download_button(
            label="📊 Download Metrics (JSON)",
            data=honest_json,
            file_name="evaluation_metrics.json",
            mime="application/json"
        )

with col2:
    if Path("data/eval/similarity_proof_all_queries.json").exists():
        with open("data/eval/similarity_proof_all_queries.json", "r") as f:
            proof_data = f.read()
        st.download_button(
            label="🔍 Download Detailed Analysis (JSON)",
            data=proof_data,
            file_name="detailed_analysis.json",
            mime="application/json"
        )

with col3:
    if Path("data/eval/professional_evaluation_report.html").exists():
        with open("data/eval/professional_evaluation_report.html", "rb") as f:
            report_data = f.read()
        st.download_button(
            label="📋 Download Full Report (HTML)",
            data=report_data,
            file_name="professional_evaluation_report.html",
            mime="text/html"
        )

# Footer
st.markdown("""
<div style="text-align: center; margin-top: 3rem; padding: 2rem; background-color: #f8fafc; border-radius: 12px; border: 1px solid #e5e7eb;">
    <h5 style="color: #1f2937; margin: 0;">RAG System Document Retrieval Evaluation</h5>
    <p style="color: #6b7280; margin: 0.5rem 0 0 0; font-size: 0.9rem;">Professional Assessment Dashboard</p>
</div>
""", unsafe_allow_html=True)
