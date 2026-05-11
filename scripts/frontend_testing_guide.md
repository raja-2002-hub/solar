# Frontend Exhaustive Testing Guide

## Overview
Comprehensive testing guide for frontend integration with the AI API.

## Critical Test Scenarios

### 1. Redaction Token Removal
**Test**: Verify no `[EMAIL]`, `[NAME]`, `[DOB]`, etc. appear in final responses
**Steps**:
1. Submit queries containing PII
2. Check that responses are clean (no redaction tokens)
3. Verify tokens are removed but content remains readable

**Expected**: Clean responses without placeholder tokens

### 2. Placeholder Removal
**Test**: Verify no `{PLACEHOLDER}` or `[PLACEHOLDER]` patterns in responses
**Steps**:
1. Submit various queries
2. Check response text for any bracket/brace patterns
3. Verify text is natural and complete

**Expected**: No placeholder artifacts

### 3. Citation Display
**Test**: Verify citations display correctly for different hospitals
**Steps**:
1. Query with hospital context set
2. Check citation formatting
3. Verify hospital names are correctly displayed
4. Check citation URLs are clickable and valid
5. Test with different hospitals

**Expected**: 
- Citations show correct hospital names
- URLs are HTML-first (not PDFs)
- No duplicate citations
- Dates display correctly (not "n.d." when available)

### 4. Hospital Context Handling
**Test**: Verify hospital-specific context is applied subtly
**Steps**:
1. Query with hospital_id set
2. Verify responses prioritize hospital-specific info when available
3. Verify responses don't overly emphasize hospital in every answer
4. Test fallback to national/state sources

**Expected**: 
- Subtle preference for hospital context
- Natural responses without forced hospital mentions
- Proper fallback when hospital data unavailable

### 5. Multi-Language Support
**Test**: Verify multi-language queries are handled
**Steps**:
1. Submit queries in Spanish, French, Chinese, Arabic, etc.
2. Verify responses acknowledge language or respond appropriately
3. Verify English fallback works

**Expected**: 
- Language detected correctly
- Appropriate response (may be in detected language or English with acknowledgment)
- Graceful fallback

### 6. Error Handling (500 Errors)
**Test**: Verify graceful error handling
**Steps**:
1. Simulate API errors
2. Check error messages are user-friendly
3. Verify no raw exception traces exposed
4. Test timeout scenarios

**Expected**: 
- User-friendly error messages
- No technical details exposed
- Proper HTTP status codes

### 7. Hallucination Prevention
**Test**: Verify responses are grounded in context
**Steps**:
1. Submit queries with limited context
2. Verify responses don't invent facts
3. Check responses acknowledge limitations
4. Verify no fake citations

**Expected**: 
- Responses acknowledge when info is missing
- No fabricated numbers/dates
- No citations to non-existent sources

### 8. Claude Integration
**Test**: Verify Claude model is working correctly
**Steps**:
1. Check response quality
2. Verify guardrails are working
3. Test with various query types

**Expected**: 
- High-quality responses
- Proper safety guardrails
- Consistent behavior

## Frontend UI Tests

### Response Display
- [ ] Responses display without placeholder tokens
- [ ] Citations render correctly with clickable links
- [ ] Hospital names display correctly in citations
- [ ] Long responses wrap properly
- [ ] Markdown/formatting displays correctly

### Error States
- [ ] Error messages display user-friendly text
- [ ] Loading states show appropriately
- [ ] Timeout errors are handled gracefully
- [ ] Network errors show retry options

### Interactive Elements
- [ ] Citation links are clickable
- [ ] Links open in new tab/window
- [ ] Copy functionality works
- [ ] Share functionality works (if implemented)

### Responsive Design
- [ ] Mobile layout works correctly
- [ ] Tablet layout works correctly
- [ ] Desktop layout works correctly
- [ ] Text is readable at all sizes

## API Integration Tests

### Endpoints
- [ ] `/ai/answer` returns correct format
- [ ] `/ai/status` returns correct status
- [ ] Error responses follow correct schema

### Response Schema
```json
{
  "answer": "string (no placeholders)",
  "citations": ["array of formatted citations"],
  "citation_urls": ["array of URLs"],
  "safety": {
    "action": "allow|helpful_response|template_only",
    "reasons": ["array"],
    "severity": "low|medium|high"
  },
  "disclaimer": "string",
  "latency_ms": 0,
  "k_used": 0
}
```

## Performance Tests

- [ ] Response times < 5 seconds for normal queries
- [ ] No UI freezing during requests
- [ ] Proper loading indicators
- [ ] Concurrent requests handled correctly

## Security Tests

- [ ] PII is redacted in logs
- [ ] PII is not exposed in responses
- [ ] Authentication works correctly
- [ ] Authorization checks work

## Accessibility Tests

- [ ] Screen reader compatible
- [ ] Keyboard navigation works
- [ ] Color contrast meets WCAG standards
- [ ] Focus indicators visible

## Browser Compatibility

- [ ] Chrome/Edge (Chromium)
- [ ] Firefox
- [ ] Safari
- [ ] Mobile browsers (iOS Safari, Chrome Mobile)

## Regression Tests

Run after each deployment:
1. All critical scenarios above
2. Previous bug fixes still work
3. No new placeholders introduced
4. Citations still format correctly

## Automated Test Scripts

See `scripts/test_frontend_integration.py` (to be created) for automated testing.

## Reporting Issues

When reporting issues, include:
- Browser and version
- Query text
- Expected vs actual behavior
- Screenshots if applicable
- Console errors if any

