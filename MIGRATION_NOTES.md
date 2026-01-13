# X API v2 Migration Notes

## Overview

This document describes the migration from Twitter API v1.1 to X API v2 (Twitter API v2) completed for this application.

## Changes Made

### 1. Dependencies (`lambdas/poller/requirements.txt`)

**Before:**
```
python-twitter
requests
boto3
```

**After:**
```
tweepy>=4.14.0
requests
boto3
```

### 2. Poller Lambda Function (`lambdas/poller/index.py`)

#### Authentication
- **Changed from:** `twitter.Api` with OAuth 1.0a
- **Changed to:** `tweepy.Client` with OAuth 1.0a (backward compatible)
- **SSM Parameters:** No changes required - still uses same parameters:
  - `consumer_key`
  - `consumer_secret`
  - `access_token`
  - `access_token_secret`

#### API Endpoints
- **Changed from:** `GetSearch()` (v1.1 endpoint)
- **Changed to:** `search_recent_tweets()` (v2 endpoint)
- **Search capability:** Now searches tweets from the last 7 days only

#### Response Format
The X API v2 has a different response structure. The poller now:
1. Receives v2 format from X API
2. Transforms it to v1.1-compatible format
3. Passes transformed data to parser (no parser changes needed)

**V2 Response Structure:**
```python
{
    'data': [...],          # Array of tweets
    'includes': {
        'media': [...],     # Media objects
        'users': [...]      # User objects
    },
    'meta': {
        'next_token': '...' # Pagination token
    }
}
```

**Transformed to V1.1 Structure:**
```python
{
    'id': ...,
    'id_str': '...',
    'text': '...',
    'full_text': '...',
    'extended_entities': {
        'media': [
            {
                'id_str': '...',
                'type': 'photo',
                'media_url_https': '...'
            }
        ]
    }
}
```

#### Pagination
- **Changed from:** `max_id` based pagination
- **Changed to:** `next_token` based pagination
- **Checkpoint logic:** Updated to track newest tweet ID instead of max_id

#### Field Expansions
The poller now explicitly requests fields via X API v2 parameters:
- `expansions`: `['attachments.media_keys', 'author_id']`
- `tweet_fields`: `['id', 'text', 'created_at', 'attachments']`
- `media_fields`: `['media_key', 'type', 'url', 'preview_image_url']`

### 3. Parser Lambda Function (`lambdas/parser/index.py`)

**No functional changes required** - The parser continues to work with the same data structure because the poller transforms v2 responses to v1.1-compatible format.

**Changes made:**
- Added documentation comments explaining it now processes X API v2 data

### 4. Documentation (`README.md`)

Updated to reflect:
- X API v2 usage
- Updated instructions for creating X API credentials
- Migration notes section
- Note about 7-day search limitation
- Guidance for Academic Research access (for full-archive search)

## Migration Benefits

1. **Future-proof:** Uses current X API v2 (v1.1 is deprecated)
2. **Backward Compatible:** No changes to SSM parameters or authentication flow
3. **Rate Limiting:** Built-in rate limit handling with `wait_on_rate_limit=True`
4. **Better Error Handling:** Improved exception handling and logging
5. **Modern Library:** Uses actively maintained tweepy 4.x

## Limitations

### 7-Day Search Window
X API v2's `search_recent_tweets` only searches tweets from the last 7 days. To search older tweets:

1. Apply for Academic Research access at https://developer.twitter.com/en/products/twitter-api/academic-research
2. Update the poller to use `search_all_tweets()` instead of `search_recent_tweets()`

### Rate Limits
X API v2 has different rate limits than v1.1:
- **search_recent_tweets:** 450 requests per 15 minutes (per user)
- **search_all_tweets:** 300 requests per 15 minutes (Academic Research only)

The application handles rate limits automatically with `wait_on_rate_limit=True`.

## Testing Recommendations

1. **Authentication Test:**
   - Verify SSM parameters are correctly configured
   - Confirm tweepy.Client initializes successfully
   - Check for authentication errors in CloudWatch Logs

2. **Search Functionality:**
   - Test with various search queries
   - Verify tweets are retrieved correctly
   - Check media attachments are processed

3. **Pagination:**
   - Test with search queries that return more than 100 tweets
   - Verify next_token pagination works correctly
   - Confirm checkpoint tracking is accurate

4. **Data Processing:**
   - Verify parser processes transformed data correctly
   - Check Step Functions are invoked with correct format
   - Confirm images are identified and processed

5. **Error Handling:**
   - Test behavior when rate limited
   - Verify error logging in CloudWatch
   - Check graceful handling of API errors

## Rollback Plan

If issues arise, to rollback:

1. Revert `lambdas/poller/requirements.txt`:
   ```
   python-twitter
   requests
   boto3
   ```

2. Revert `lambdas/poller/index.py` to use:
   - `import twitter` instead of `import tweepy`
   - `twitter.Api()` instead of `tweepy.Client()`
   - `GetSearch()` instead of `search_recent_tweets()`
   - `max_id` pagination instead of `next_token`

3. Redeploy using `sam build && sam deploy`

## Support

For issues related to:
- **X API v2:** https://developer.twitter.com/en/docs/twitter-api
- **Tweepy Library:** https://docs.tweepy.org/
- **Application Issues:** File an issue in the repository

## Additional Resources

- [X API v2 Documentation](https://developer.twitter.com/en/docs/twitter-api)
- [Tweepy Documentation](https://docs.tweepy.org/)
- [X API v2 Migration Guide](https://developer.twitter.com/en/docs/twitter-api/migrate)
- [Tweepy v4 Changelog](https://github.com/tweepy/tweepy/blob/master/CHANGELOG.md)
