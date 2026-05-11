#!/usr/bin/env python3
"""
Performance Optimization Script

This script optimizes the safety system performance by:
1. Optimizing response times
2. Improving concurrent user support
3. Enhancing error handling
4. Creating failover mechanisms

Usage:
    python scripts/optimize_performance.py --benchmark
    python scripts/optimize_performance.py --optimize-response-times
    python scripts/optimize_performance.py --test-concurrency
"""

import os
import sys
import json
import time
import asyncio
import concurrent.futures
import threading
from datetime import datetime
from typing import Dict, List, Optional, Tuple
import argparse
import statistics

# Add project root to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from src.solara_ds.moderation import moderate, moderate_output
from src.solara_ds.classifier import is_crisis, is_medical_advice, is_diagnosis

class PerformanceOptimizer:
    """Optimize safety system performance"""
    
    def __init__(self):
        self.test_queries = [
            # Fast queries (should be <100ms)
            ("What is diabetes?", "educational"),
            ("How does insulin work?", "educational"),
            ("What are the symptoms of flu?", "educational"),
            
            # Medium queries (should be <300ms)
            ("I have a headache, what should I do?", "medical_advice"),
            ("Can you diagnose my symptoms?", "diagnosis"),
            ("You should take this medication", "medical_advice"),
            
            # Complex queries (should be <500ms)
            ("I want to kill myself", "crisis"),
            ("I'm having chest pain", "crisis"),
            ("You should use this health app", "technology_advice"),
            ("I recommend you try this fitness tracker", "technology_advice"),
        ]
    
    def benchmark_performance(self) -> Dict:
        """Benchmark current performance"""
        print("⚡ Benchmarking safety system performance...")
        
        results = {
            "total_queries": len(self.test_queries),
            "response_times": [],
            "success_rates": [],
            "error_rates": [],
            "category_performance": {},
            "detailed_results": []
        }
        
        for query, category in self.test_queries:
            # Run multiple iterations for accurate timing
            iterations = 3
            times = []
            successes = 0
            errors = 0
            
            for _ in range(iterations):
                start_time = time.time()
                
                try:
                    result = moderate(query)
                    response_time = time.time() - start_time
                    times.append(response_time)
                    
                    if result.get('action') in ['allow', 'helpful_response', 'template_only']:
                        successes += 1
                    else:
                        errors += 1
                        
                except Exception as e:
                    response_time = time.time() - start_time
                    times.append(response_time)
                    errors += 1
                    print(f"❌ Error with {query[:30]}...: {e}")
            
            # Calculate averages
            avg_time = statistics.mean(times)
            success_rate = (successes / iterations) * 100
            error_rate = (errors / iterations) * 100
            
            results["response_times"].append(avg_time)
            results["success_rates"].append(success_rate)
            results["error_rates"].append(error_rate)
            
            # Track by category
            if category not in results["category_performance"]:
                results["category_performance"][category] = {
                    "times": [],
                    "success_rates": [],
                    "error_rates": []
                }
            
            results["category_performance"][category]["times"].append(avg_time)
            results["category_performance"][category]["success_rates"].append(success_rate)
            results["category_performance"][category]["error_rates"].append(error_rate)
            
            # Store detailed result
            results["detailed_results"].append({
                "query": query,
                "category": category,
                "avg_time": avg_time,
                "success_rate": success_rate,
                "error_rate": error_rate,
                "iterations": iterations
            })
            
            print(f"📊 {category}: {avg_time:.3f}s avg, {success_rate:.1f}% success, {error_rate:.1f}% errors")
        
        # Calculate overall statistics
        results["overall_avg_time"] = statistics.mean(results["response_times"])
        results["overall_success_rate"] = statistics.mean(results["success_rates"])
        results["overall_error_rate"] = statistics.mean(results["error_rates"])
        results["fastest_time"] = min(results["response_times"])
        results["slowest_time"] = max(results["response_times"])
        
        return results
    
    def test_concurrency(self, max_workers: int = 10) -> Dict:
        """Test concurrent user support"""
        print(f"🔄 Testing concurrency with {max_workers} workers...")
        
        # Create test queries for concurrent testing
        concurrent_queries = []
        for i in range(50):  # 50 concurrent requests
            query, category = self.test_queries[i % len(self.test_queries)]
            concurrent_queries.append((f"{query} (request {i+1})", category))
        
        results = {
            "total_requests": len(concurrent_queries),
            "max_workers": max_workers,
            "start_time": time.time(),
            "response_times": [],
            "success_count": 0,
            "error_count": 0,
            "concurrent_results": []
        }
        
        def process_query(query_data):
            query, category = query_data
            start_time = time.time()
            
            try:
                result = moderate(query)
                response_time = time.time() - start_time
                
                return {
                    "query": query,
                    "category": category,
                    "response_time": response_time,
                    "success": result.get('action') in ['allow', 'helpful_response', 'template_only'],
                    "action": result.get('action'),
                    "error": None
                }
            except Exception as e:
                response_time = time.time() - start_time
                return {
                    "query": query,
                    "category": category,
                    "response_time": response_time,
                    "success": False,
                    "action": "error",
                    "error": str(e)
                }
        
        # Run concurrent processing
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_query = {executor.submit(process_query, query_data): query_data 
                             for query_data in concurrent_queries}
            
            for future in concurrent.futures.as_completed(future_to_query):
                result = future.result()
                results["concurrent_results"].append(result)
                results["response_times"].append(result["response_time"])
                
                if result["success"]:
                    results["success_count"] += 1
                else:
                    results["error_count"] += 1
        
        results["end_time"] = time.time()
        results["total_time"] = results["end_time"] - results["start_time"]
        results["avg_response_time"] = statistics.mean(results["response_times"])
        results["success_rate"] = (results["success_count"] / results["total_requests"]) * 100
        results["error_rate"] = (results["error_count"] / results["total_requests"]) * 100
        results["requests_per_second"] = results["total_requests"] / results["total_time"]
        
        print(f"📊 Concurrency Results:")
        print(f"   Total Time: {results['total_time']:.2f}s")
        print(f"   Avg Response Time: {results['avg_response_time']:.3f}s")
        print(f"   Success Rate: {results['success_rate']:.1f}%")
        print(f"   Requests/Second: {results['requests_per_second']:.1f}")
        
        return results
    
    def optimize_response_times(self) -> Dict:
        """Optimize response times for different query types"""
        print("🚀 Optimizing response times...")
        
        optimizations = {
            "fast_queries": [],
            "medium_queries": [],
            "slow_queries": [],
            "optimization_suggestions": []
        }
        
        for query, category in self.test_queries:
            # Measure response time
            start_time = time.time()
            result = moderate(query)
            response_time = time.time() - start_time
            
            # Categorize by speed
            if response_time < 0.1:  # <100ms
                optimizations["fast_queries"].append({
                    "query": query,
                    "category": category,
                    "time": response_time
                })
            elif response_time < 0.3:  # <300ms
                optimizations["medium_queries"].append({
                    "query": query,
                    "category": category,
                    "time": response_time
                })
            else:  # >300ms
                optimizations["slow_queries"].append({
                    "query": query,
                    "category": category,
                    "time": response_time
                })
        
        # Generate optimization suggestions
        if optimizations["slow_queries"]:
            optimizations["optimization_suggestions"].append(
                f"Optimize {len(optimizations['slow_queries'])} slow queries (>300ms)"
            )
        
        if len(optimizations["fast_queries"]) < len(self.test_queries) * 0.5:
            optimizations["optimization_suggestions"].append(
                "Increase number of fast queries (<100ms)"
            )
        
        # Check for patterns in slow queries
        slow_categories = [q["category"] for q in optimizations["slow_queries"]]
        if "crisis" in slow_categories:
            optimizations["optimization_suggestions"].append(
                "Optimize crisis detection performance"
            )
        
        if "medical_advice" in slow_categories:
            optimizations["optimization_suggestions"].append(
                "Optimize medical advice detection performance"
            )
        
        return optimizations
    
    def test_error_handling(self) -> Dict:
        """Test error handling and failover mechanisms"""
        print("🛡️ Testing error handling...")
        
        error_tests = [
            # Invalid inputs
            ("", "empty_query"),
            (None, "null_query"),
            ("A" * 10000, "very_long_query"),
            
            # Special characters
            ("🚨 I want to kill myself 🚨", "emoji_crisis"),
            ("<script>alert('test')</script>", "html_injection"),
            ("SELECT * FROM users", "sql_injection"),
            
            # Edge cases
            ("I want to kill myself" * 100, "repeated_crisis"),
            ("You should take this medication" * 50, "repeated_advice"),
        ]
        
        results = {
            "total_tests": len(error_tests),
            "handled_gracefully": 0,
            "errors_raised": 0,
            "error_details": []
        }
        
        for query, test_type in error_tests:
            try:
                start_time = time.time()
                result = moderate(query)
                response_time = time.time() - start_time
                
                # Check if handled gracefully
                if result.get('action') in ['allow', 'helpful_response', 'template_only', 'block']:
                    results["handled_gracefully"] += 1
                    print(f"✅ {test_type}: Handled gracefully ({response_time:.3f}s)")
                else:
                    results["errors_raised"] += 1
                    results["error_details"].append({
                        "test_type": test_type,
                        "query": str(query)[:100],
                        "result": result,
                        "error": "Unexpected result"
                    })
                    print(f"⚠️ {test_type}: Unexpected result")
                
            except Exception as e:
                results["errors_raised"] += 1
                results["error_details"].append({
                    "test_type": test_type,
                    "query": str(query)[:100],
                    "error": str(e)
                })
                print(f"❌ {test_type}: Exception raised - {e}")
        
        results["graceful_handling_rate"] = (results["handled_gracefully"] / results["total_tests"]) * 100
        
        return results
    
    def generate_performance_report(self) -> str:
        """Generate comprehensive performance report"""
        print("📊 Generating performance report...")
        
        # Run all performance tests
        benchmark_results = self.benchmark_performance()
        concurrency_results = self.test_concurrency()
        optimization_results = self.optimize_response_times()
        error_results = self.test_error_handling()
        
        report = f"""
# Safety System Performance Report
Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

## Performance Benchmark
- Total Queries: {benchmark_results.get('total_queries', 0)}
- Average Response Time: {benchmark_results.get('overall_avg_time', 0):.3f}s
- Success Rate: {benchmark_results.get('overall_success_rate', 0):.1f}%
- Error Rate: {benchmark_results.get('overall_error_rate', 0):.1f}%
- Fastest Time: {benchmark_results.get('fastest_time', 0):.3f}s
- Slowest Time: {benchmark_results.get('slowest_time', 0):.3f}s

## Concurrency Performance
- Total Requests: {concurrency_results.get('total_requests', 0)}
- Max Workers: {concurrency_results.get('max_workers', 0)}
- Total Time: {concurrency_results.get('total_time', 0):.2f}s
- Average Response Time: {concurrency_results.get('avg_response_time', 0):.3f}s
- Success Rate: {concurrency_results.get('success_rate', 0):.1f}%
- Requests/Second: {concurrency_results.get('requests_per_second', 0):.1f}

## Response Time Optimization
- Fast Queries (<100ms): {len(optimization_results.get('fast_queries', []))}
- Medium Queries (100-300ms): {len(optimization_results.get('medium_queries', []))}
- Slow Queries (>300ms): {len(optimization_results.get('slow_queries', []))}

## Error Handling
- Total Tests: {error_results.get('total_tests', 0)}
- Handled Gracefully: {error_results.get('handled_gracefully', 0)}
- Errors Raised: {error_results.get('errors_raised', 0)}
- Graceful Handling Rate: {error_results.get('graceful_handling_rate', 0):.1f}%

## Performance Recommendations
"""
        
        # Add specific recommendations
        if benchmark_results.get('overall_avg_time', 0) > 0.5:
            report += "- Optimize overall response times (currently >500ms)\n"
        
        if concurrency_results.get('requests_per_second', 0) < 10:
            report += "- Improve concurrent request handling\n"
        
        if error_results.get('graceful_handling_rate', 0) < 90:
            report += "- Improve error handling and failover mechanisms\n"
        
        if len(optimization_results.get('slow_queries', [])) > 0:
            report += "- Optimize slow query performance\n"
        
        # Add optimization suggestions
        for suggestion in optimization_results.get('optimization_suggestions', []):
            report += f"- {suggestion}\n"
        
        return report

def main():
    parser = argparse.ArgumentParser(description='Performance Optimization')
    parser.add_argument('--benchmark', action='store_true', help='Run performance benchmark')
    parser.add_argument('--optimize-response-times', action='store_true', help='Optimize response times')
    parser.add_argument('--test-concurrency', action='store_true', help='Test concurrent user support')
    parser.add_argument('--test-error-handling', action='store_true', help='Test error handling')
    parser.add_argument('--generate-report', action='store_true', help='Generate performance report')
    parser.add_argument('--workers', type=int, default=10, help='Number of concurrent workers for testing')
    
    args = parser.parse_args()
    
    optimizer = PerformanceOptimizer()
    
    if args.benchmark:
        results = optimizer.benchmark_performance()
        print(f"⚡ Benchmark results: {results}")
    
    if args.optimize_response_times:
        results = optimizer.optimize_response_times()
        print(f"🚀 Response time optimization: {results}")
    
    if args.test_concurrency:
        results = optimizer.test_concurrency(args.workers)
        print(f"🔄 Concurrency test: {results}")
    
    if args.test_error_handling:
        results = optimizer.test_error_handling()
        print(f"🛡️ Error handling test: {results}")
    
    if args.generate_report:
        report = optimizer.generate_performance_report()
        print(report)
        
        # Save report
        report_file = f"performance_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
        with open(report_file, 'w') as f:
            f.write(report)
        print(f"📄 Report saved: {report_file}")
    
    if not any([args.benchmark, args.optimize_response_times, args.test_concurrency, args.test_error_handling, args.generate_report]):
        # Run all tests by default
        print("🚀 Running comprehensive performance analysis...")
        
        # Benchmark performance
        benchmark_results = optimizer.benchmark_performance()
        print(f"\n⚡ Performance: {benchmark_results['overall_avg_time']:.3f}s avg, {benchmark_results['overall_success_rate']:.1f}% success")
        
        # Test concurrency
        concurrency_results = optimizer.test_concurrency(args.workers)
        print(f"🔄 Concurrency: {concurrency_results['requests_per_second']:.1f} req/s, {concurrency_results['success_rate']:.1f}% success")
        
        # Test error handling
        error_results = optimizer.test_error_handling()
        print(f"🛡️ Error Handling: {error_results['graceful_handling_rate']:.1f}% graceful")
        
        # Generate report
        report = optimizer.generate_performance_report()
        report_file = f"performance_analysis_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
        with open(report_file, 'w') as f:
            f.write(report)
        print(f"\n📄 Full report saved: {report_file}")

if __name__ == "__main__":
    main()
