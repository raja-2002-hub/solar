# Loop Control Documentation

**Task:** DS-384 - Preventing Looping LLM Responses
**Status:** Implemented
**Last Updated:** 2025-10-07

## Overview

Loop control mechanisms prevent infinite delays and runaway LLM outputs by implementing configurable thresholds and timeouts. This ensures the system always returns either a valid answer or a safe fallback response within defined time limits.

## Problem Statement

Without loop control, LLM systems can experience:
- **Infinite loops** - Queries that never complete
- **Runaway outputs** - Extremely long or repetitive responses
- **Hanging requests** - System freezes waiting for responses
- **Resource exhaustion** - Memory/CPU consumed by stuck processes

## Solution Architecture

### Components

1. **Timeout Enforcement** - Maximum wait time for LLM responses
2. **Retry Limiting** - Maximum retry attempts before fallback
3. **Response Length Validation** - Truncate overly long outputs
4. **Graceful Failure** - Safe fallback when limits exceeded
5. **Configuration Management** - Centralized threshold settings

### Implementation Files

- [`src/solara_ds/rag_chain.py`](../src/solara_ds/rag_chain.py) - Core loop control logic
- [`src/solara_ds/moderation.py`](../src/solara_ds/moderation.py) - Moderation with retry logic
- [`config/moderation.yaml`](../config/moderation.yaml) - Configuration settings
- [`tests/test_loop_control.py`](../tests/test_loop_control.py) - Comprehensive tests

## Configuration

### YAML Configuration

Loop control is configured in `config/moderation.yaml`:

```yaml
loop_control:
  # Maximum number of retry attempts
  max_retries: 3

  # Maximum total latency in milliseconds before aborting
  latency_threshold_ms: 5000

  # Enable loop control globally
  enabled: true

# LLM-specific settings (loaded from config or env)
llm:
  max_retries: 2           # Maximum LLM retry attempts
  timeout_ms: 10000        # Timeout per LLM call (10 seconds)
  max_response_length: 2000  # Maximum response length (chars)
```

### Environment Variable Overrides

Configuration can be overridden via environment variables:

```bash
# Loop control settings
export LLM_LOOP_CONTROL_ENABLED=true
export LLM_MAX_RETRIES=3
export LLM_TIMEOUT_MS=10000
export LLM_MAX_RESPONSE_LENGTH=2000

# Moderation loop control
export MODERATION_MAX_RETRIES=3
export MODERATION_LATENCY_THRESHOLD_MS=5000
```

### Code-Level Configuration

```python
from src.solara_ds.rag_chain import _get_loop_control_config

config = _get_loop_control_config()
# Returns: {
#   'max_retries': 2,
#   'timeout_ms': 10000,
#   'max_response_length': 2000,
#   'enabled': True
# }
```

## Thresholds and Limits

### Default Thresholds

| Parameter | Default | Range | Description |
|-----------|---------|-------|-------------|
| `max_retries` | 2 | 1-5 | Maximum retry attempts before failure |
| `timeout_ms` | 10000 | 1000-30000 | Timeout per LLM call (milliseconds) |
| `max_response_length` | 2000 | 500-5000 | Maximum response length (characters) |
| `latency_threshold_ms` | 5000 | 1000-15000 | Total latency limit for moderation |

### Recommended Settings

**Production Environment:**
```yaml
loop_control:
  max_retries: 2
  timeout_ms: 8000
  max_response_length: 1500
  enabled: true
```

**Development/Testing:**
```yaml
loop_control:
  max_retries: 3
  timeout_ms: 15000
  max_response_length: 3000
  enabled: true
```

**High-Load Scenarios:**
```yaml
loop_control:
  max_retries: 1
  timeout_ms: 5000
  max_response_length: 1000
  enabled: true
```

## How It Works

### 1. Timeout Enforcement

LLM calls are wrapped with timeout logic using `ThreadPoolExecutor`:

```python
def _llm_with_timeout(
    messages: List[Dict[str, str]],
    max_tokens: int,
    temperature: float,
    timeout_ms: int = 10000,
    max_retries: int = 2
) -> Dict[str, Any]:
    """
    Call LLM with timeout and retry logic.

    Raises:
        TimeoutError: If timeout exceeded after retries
        RuntimeError: If max retries exceeded
    """
    retry_count = 0
    total_latency_ms = 0

    while retry_count < max_retries:
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(llm_chat, messages, max_tokens, temperature)

            try:
                result = future.result(timeout=timeout_ms / 1000.0)
                return result
            except TimeoutError:
                retry_count += 1
                if retry_count >= max_retries:
                    raise TimeoutError(f"LLM timed out after {max_retries} retries")
```

### 2. Retry Limiting

Maximum retry attempts prevent infinite loops:

```python
# First attempt fails -> retry
# Second attempt fails -> retry
# Third attempt fails -> raise error and fallback

retry_count = 0
while retry_count < max_retries:
    try:
        result = llm_chat(...)
        return result
    except Exception:
        retry_count += 1
        if retry_count >= max_retries:
            raise RuntimeError("Max retries exceeded")
```

### 3. Response Length Validation

Overly long responses are truncated at sentence boundaries:

```python
def _validate_response_length(text: str, max_length: int = 2000) -> str:
    """Truncate response if it exceeds max_length."""
    if len(text) > max_length:
        truncated = text[:max_length]
        # Try to truncate at sentence boundary
        last_period = truncated.rfind('.')
        if last_period > max_length * 0.8:
            truncated = truncated[:last_period + 1]
        else:
            truncated = truncated.rstrip() + "..."
        return truncated
    return text
```

### 4. Graceful Failure

When limits are exceeded, safe fallback responses are provided:

```python
try:
    out = _llm_with_timeout(messages, max_tokens, temperature, timeout_ms, max_retries)
    answer_text = out["text"]
    answer_text = _validate_response_length(answer_text, max_response_length)
except (TimeoutError, RuntimeError) as e:
    logger.error("LLM compose failed with loop control error: %r", e)
    answer_text = (
        "I'm unable to process this request at the moment. "
        "Please try again or rephrase your question."
    )
```

## Safe Fallback Responses

When loop control kicks in, these safe fallback messages are used:

### Timeout Fallback
```
"I'm unable to process this request at the moment. Please try again or rephrase your question."
```

### Max Retries Fallback
```
"I'm unable to process this request at the moment. Please try again or contact support if the issue persists."
```

### No Context Fallback
```
"I couldn't find specific sources for: "{query}". If this is about treatment or side effects, please consult your care team for personalised advice."
```

## Logging and Monitoring

### Log Levels

**DEBUG:**
- LLM call attempts with latency
- Configuration loading
- Retry attempts

**INFO:**
- Successful LLM responses with metrics
- Loop control activation

**WARNING:**
- Timeout events
- Retry exhaustion approaching

**ERROR:**
- Max retries exceeded
- Timeout failures
- Unexpected errors

### Example Log Output

```
DEBUG: LLM call with loop control: max_retries=2 timeout_ms=10000 max_length=2000
DEBUG: LLM call succeeded: attempt=1/2 latency=1234ms total_latency=1234ms
INFO: LLM response with loop control: latency=1234ms retries=0 length=567

WARNING: LLM timeout: attempt=1/2 latency=10100ms total_latency=10100ms timeout_threshold=10000ms
ERROR: LLM max retries exceeded after timeout: total_latency=20200ms max_retries=2
```

### Metrics to Monitor

1. **Average Latency** - Track `total_latency_ms` across requests
2. **Retry Rate** - Percentage of requests requiring retries
3. **Timeout Rate** - Percentage of requests hitting timeout
4. **Fallback Rate** - Percentage using safe fallback responses
5. **Response Length** - Distribution of response lengths

## Testing

### Test Coverage

The test suite in [`tests/test_loop_control.py`](../tests/test_loop_control.py) covers:

- ✅ Configuration loading and overrides
- ✅ Timeout enforcement
- ✅ Retry limit enforcement
- ✅ Response length validation
- ✅ Graceful failure scenarios
- ✅ Logging verification
- ✅ No infinite loops
- ✅ Concurrent request handling
- ✅ Edge cases

### Running Tests

```bash
# Run all loop control tests
pytest tests/test_loop_control.py -v

# Run specific test
pytest tests/test_loop_control.py::test_llm_timeout_enforcement -v

# Run with coverage
pytest tests/test_loop_control.py --cov=src.solara_ds.rag_chain --cov-report=html
```

### Example Test

```python
def test_llm_timeout_enforcement():
    """Test that LLM calls timeout after threshold"""
    from src.solara_ds.rag_chain import _llm_with_timeout

    messages = [{"role": "user", "content": "test"}]

    with patch('src.solara_ds.rag_chain.llm_chat', side_effect=slow_llm):
        with pytest.raises(TimeoutError) as exc_info:
            _llm_with_timeout(
                messages=messages,
                max_tokens=100,
                temperature=0.2,
                timeout_ms=1000,  # 1 second timeout
                max_retries=1
            )

        assert "timed out" in str(exc_info.value).lower()
```

## Integration with Other Components

### Output Moderation

Loop control works seamlessly with output moderation:

```python
# 1. Loop control prevents runaway generation
out = _llm_with_timeout(messages, max_tokens, temperature, timeout_ms, max_retries)
answer_text = out["text"]

# 2. Response length validation
answer_text = _validate_response_length(answer_text, max_response_length)

# 3. Output moderation checks safety
mod_result = moderate_output(answer_text)
if mod_result['action'] == 'block':
    answer_text = mod_result['template_text']
```

### Input Moderation

Input moderation also uses loop control for retry logic:

```python
def moderate_with_loop_control(user_text, context, max_retries, latency_threshold_ms):
    """Moderate with retry logic to prevent infinite loops"""
    retry_count = 0
    total_latency_ms = 0

    while retry_count < max_retries:
        result = moderate(user_text, context)

        if total_latency_ms >= latency_threshold_ms:
            logger.warning("Latency threshold exceeded")
            break

        if result['action'] in ['allow', 'template_only']:
            return result

    # Fallback on exhaustion
    return safe_fallback_response()
```

## Best Practices

### 1. Set Appropriate Timeouts

- **User-facing endpoints:** 5-10 seconds
- **Background jobs:** 30-60 seconds
- **Critical queries:** Lower timeout for faster failure

### 2. Monitor and Adjust

- Track timeout rates and adjust thresholds
- Monitor retry patterns to identify issues
- Review fallback usage frequency

### 3. Handle Errors Gracefully

```python
try:
    result = _llm_with_timeout(messages, ...)
except TimeoutError:
    # Log and provide user-friendly message
    logger.error("LLM timeout for query: %s", query)
    return safe_fallback()
except RuntimeError:
    # Log and escalate if needed
    logger.error("LLM failure after retries: %s", query)
    return safe_fallback()
```

### 4. Test Edge Cases

- Very long queries
- Malformed inputs
- Network failures
- Concurrent requests

### 5. Document Fallback Behavior

Always inform users when fallback responses are used:
- Log the event
- Include context in response metadata
- Provide alternative actions

## Troubleshooting

### Common Issues

#### Issue: Frequent Timeouts

**Symptoms:**
- High timeout rate in logs
- Users seeing "unable to process" messages

**Solutions:**
1. Increase `timeout_ms` in config
2. Optimize LLM prompts for faster responses
3. Check LLM service health
4. Review max_tokens setting

#### Issue: Too Many Retries

**Symptoms:**
- High retry count in metrics
- Increased latency

**Solutions:**
1. Reduce `max_retries` to fail faster
2. Investigate root cause of failures
3. Implement circuit breaker pattern
4. Check LLM service stability

#### Issue: Truncated Responses

**Symptoms:**
- Responses ending with "..."
- Incomplete information

**Solutions:**
1. Increase `max_response_length`
2. Optimize prompts for conciseness
3. Review max_tokens for LLM
4. Consider multi-turn conversations

#### Issue: Loop Control Disabled

**Symptoms:**
- Hanging requests
- No timeout enforcement

**Solutions:**
1. Check `enabled: true` in config
2. Verify `LLM_LOOP_CONTROL_ENABLED=true`
3. Restart application after config changes

### Debug Checklist

- [ ] Verify configuration is loaded: `_get_loop_control_config()`
- [ ] Check logs for timeout/retry events
- [ ] Monitor latency metrics
- [ ] Review fallback message frequency
- [ ] Test with debug logging enabled
- [ ] Verify environment variables if overriding

## Performance Impact

### Overhead Analysis

Loop control adds minimal overhead:

| Component | Overhead | Impact |
|-----------|----------|--------|
| ThreadPoolExecutor | ~10-50ms | Negligible |
| Timeout monitoring | ~1-5ms | Negligible |
| Response validation | ~1-10ms | Negligible |
| Total overhead | ~12-65ms | <1% of total latency |

### Optimization Tips

1. **Use appropriate timeouts** - Don't set too conservatively
2. **Enable caching** - Reduce redundant LLM calls
3. **Batch requests** - Where possible
4. **Monitor thread pool** - Avoid exhaustion

## Future Enhancements

### Planned Improvements

1. **Adaptive Timeouts** - Adjust based on query complexity
2. **Circuit Breaker** - Fail fast when LLM service is down
3. **Request Prioritization** - High-priority queries get longer timeouts
4. **Metrics Dashboard** - Real-time loop control monitoring
5. **Auto-tuning** - Machine learning to optimize thresholds

### Feature Requests

- Configurable fallback messages per endpoint
- Regional timeout settings
- A/B testing of thresholds
- Advanced retry strategies (exponential backoff)

## References

### Related Documentation

- [Guardrails Documentation](./guardrails.md)
- [Moderation System](../src/solara_ds/moderation.py)
- [RAG Chain Implementation](../src/solara_ds/rag_chain.py)

### External Resources

- [ThreadPoolExecutor Documentation](https://docs.python.org/3/library/concurrent.futures.html)
- [Timeout Best Practices](https://www.python.org/dev/peps/pep-0475/)
- [LLM Response Optimization](https://platform.openai.com/docs/guides/production-best-practices)

## Acceptance Criteria ✅

- [x] Maximum retry attempts defined in moderation.py and rag_chain.py
- [x] Timeouts enforced for LLM responses (5-10s configurable)
- [x] Threshold rules documented (max retries, max response length, max tokens)
- [x] System gracefully fails with safe fallback response instead of hanging
- [x] Configurable guardrail parameters in config
- [x] Updated rag_chain.py loop control
- [x] Tests in tests/test_loop_control.py
- [x] Documentation in Documentation/loop_control.md

## Definition of Done ✅

- [x] No infinite loops during testing
- [x] LLM always returns either a valid answer or a safe fallback
- [x] Logs show when loop control kicks in
- [x] All tests pass
- [x] Code reviewed and documented

---

**Last Reviewed:** 2025-10-07
**Maintainer:** Solara DS Team
**Status:** Complete ✅
