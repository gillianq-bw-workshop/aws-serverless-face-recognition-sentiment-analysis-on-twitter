import json
import os
import sys

import boto3
import tweepy

from boto3.dynamodb.conditions import Attr, Or
from botocore.exceptions import ClientError

LAMBDA = boto3.client('lambda')
SSM = boto3.client('ssm')
DDB = boto3.resource('dynamodb')
TABLE = DDB.Table(os.getenv('SEARCH_CHECKPOINT_TABLE_NAME'))
RECORD_KEY = 'checkpoint'

SEARCH_TEXT = os.getenv('SEARCH_TEXT')
TWEET_PROCESSOR_FUNCTION_NAME = os.getenv('TWEET_PROCESSOR_FUNCTION_NAME')
BATCH_SIZE = int(os.getenv('BATCH_SIZE'))

SSM_PARAMETER_PREFIX = os.getenv("SSM_PARAMETER_PREFIX")
CONSUMER_KEY_PARAM_NAME = '/{}/consumer_key'.format(SSM_PARAMETER_PREFIX)
CONSUMER_SECRET_PARAM_NAME = '/{}/consumer_secret'.format(SSM_PARAMETER_PREFIX)
ACCESS_TOKEN_PARAM_NAME = '/{}/access_token'.format(SSM_PARAMETER_PREFIX)
ACCESS_TOKEN_SECRET_PARAM_NAME = '/{}/access_token_secret'.format(SSM_PARAMETER_PREFIX)

def handler(event, context):
    """Forward SQS messages to Kinesis Firehose Delivery Stream."""
    for batch in _search_batches():
        LAMBDA.invoke(
            FunctionName=TWEET_PROCESSOR_FUNCTION_NAME,
            InvocationType='Event',
            Payload=json.dumps(batch)
        )

def _search_batches():
    """
    Search for tweets and yield them in batches.
    Uses X API v2 with pagination via next_token.
    """
    since_id = last_id()
    next_token = None
    
    tweets = []
    while True:
        result = search(SEARCH_TEXT, since_id=since_id, next_token=next_token)
        
        # X API v2 returns data in 'data' field, not 'statuses'
        if not result or not result.get('data'):
            # no more results
            break

        tweets = result['data']
        size = len(tweets)
        
        # Yield tweets in batches
        for i in range(0, size, BATCH_SIZE):
            yield tweets[i:min(i + BATCH_SIZE, size)]
        
        # Update checkpoint with the newest tweet ID
        if tweets:
            # X API v2 returns tweets in reverse chronological order
            # The first tweet has the newest ID
            newest_id = tweets[0]['id']
            update(newest_id)
        
        # Check if there are more pages
        next_token = result.get('meta', {}).get('next_token')
        if not next_token:
            break

def last_id():
    """Return last checkpoint tweet id."""
    result = TABLE.get_item(
        Key={'id': RECORD_KEY}
    )
    if 'Item' in result:
        return result['Item']['since_id']
    return None


def update(since_id):
    """Update checkpoint to given tweet id."""
    try:
        TABLE.put_item(
            Item={
                'id': RECORD_KEY,
                'since_id': since_id
            },
            ConditionExpression=Or(
                Attr('id').not_exists(),
                Attr('since_id').lt(since_id)
            )
        )
    except ClientError as e:
        if e.response['Error']['Code'] != 'ConditionalCheckFailedException':
            raise


def search(search_text, since_id=None, next_token=None):
    """
    Search for tweets matching the given search text using X API v2.
    
    Args:
        search_text: Query string to search for
        since_id: Return tweets with IDs greater than this (for new tweets)
        next_token: Token for pagination
    
    Returns:
        Dictionary with 'data' (list of tweets) and 'meta' (pagination info)
    """
    try:
        # Build query - X API v2 uses different query syntax
        query = search_text
        
        # X API v2: Request expansions and fields to get media information
        # expansions: Get media objects and author info
        # tweet.fields: Get full text and other tweet metadata
        # media.fields: Get media URLs and types
        response = TWITTER_CLIENT.search_recent_tweets(
            query=query,
            max_results=100,  # Maximum allowed per request
            since_id=since_id,
            next_token=next_token,
            expansions=['attachments.media_keys', 'author_id'],
            tweet_fields=['id', 'text', 'created_at', 'attachments'],
            media_fields=['media_key', 'type', 'url', 'preview_image_url']
        )
        
        # Convert tweepy Response object to dictionary format
        result = {
            'data': [],
            'meta': {}
        }
        
        if response.data:
            # Build media lookup dictionary for easy access
            media_dict = {}
            if response.includes and 'media' in response.includes:
                for media in response.includes['media']:
                    media_dict[media.media_key] = {
                        'media_key': media.media_key,
                        'type': media.type,
                        'url': getattr(media, 'url', None),
                        'preview_image_url': getattr(media, 'preview_image_url', None)
                    }
            
            # Convert tweets to v1.1-like format for compatibility with parser
            for tweet in response.data:
                tweet_dict = {
                    'id': tweet.id,
                    'id_str': str(tweet.id),
                    'text': tweet.text,
                    'full_text': tweet.text,  # For compatibility
                    'created_at': str(tweet.created_at) if hasattr(tweet, 'created_at') else None
                }
                
                # Handle media attachments
                if hasattr(tweet, 'attachments') and tweet.attachments:
                    media_keys = tweet.attachments.get('media_keys', [])
                    if media_keys:
                        extended_entities = {'media': []}
                        for media_key in media_keys:
                            if media_key in media_dict:
                                media_info = media_dict[media_key]
                                # Convert to v1.1-like structure
                                media_obj = {
                                    'id_str': media_info['media_key'],
                                    'type': media_info['type'],
                                    'media_url_https': media_info.get('url') or media_info.get('preview_image_url')
                                }
                                extended_entities['media'].append(media_obj)
                        
                        if extended_entities['media']:
                            tweet_dict['extended_entities'] = extended_entities
                
                result['data'].append(tweet_dict)
            
            # Add pagination metadata
            if response.meta:
                result['meta'] = {
                    'next_token': response.meta.get('next_token'),
                    'result_count': response.meta.get('result_count', 0)
                }
        
        return result
        
    except Exception as e:
        print(f"Error searching tweets: {str(e)}")
        raise


def _create_twitter_api():
    """
    Create and return a Tweepy Client configured for X API v2.
    Uses OAuth 1.0a authentication for backward compatibility.
    """
    parameter_names = [
            CONSUMER_KEY_PARAM_NAME,
            CONSUMER_SECRET_PARAM_NAME,
            ACCESS_TOKEN_PARAM_NAME,
            ACCESS_TOKEN_SECRET_PARAM_NAME
    ]
    result = SSM.get_parameters(
        Names=parameter_names,
        WithDecryption=True
    )

    if result['InvalidParameters']:
        raise RuntimeError(
            'Could not find expected SSM parameters containing Twitter API keys: {}'.format(parameter_names))

    param_lookup = {param['Name']: param['Value'] for param in result['Parameters']}

    # Create Tweepy Client for X API v2 with OAuth 1.0a
    return tweepy.Client(
        consumer_key=param_lookup[CONSUMER_KEY_PARAM_NAME],
        consumer_secret=param_lookup[CONSUMER_SECRET_PARAM_NAME],
        access_token=param_lookup[ACCESS_TOKEN_PARAM_NAME],
        access_token_secret=param_lookup[ACCESS_TOKEN_SECRET_PARAM_NAME],
        wait_on_rate_limit=True  # Automatically wait when rate limited
    )


TWITTER_CLIENT = _create_twitter_api()

