# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
from datetime import datetime, timedelta
import json
import urllib
import boto3
import logging
import uuid
import urllib 
import io
import os
import requests
from time import sleep
from aws_embedded_metrics import metric_scope
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all
from botocore.exceptions import ClientError

patch_all()

S3Bucket = os.getenv('Bucket')

logger = logging.getLogger()
logger.setLevel(logging.INFO)

s3 = boto3.client('s3')
s3_bucket = S3Bucket

rek = boto3.client('rekognition')

status = ["success", "error", "moderated"]
year_week = datetime.now().strftime("%Y-W%U")
year_month = datetime.now().strftime("%Y-%m")
    
@metric_scope
def handler(event, context, metrics):   
        
    r = requests.get(event["image_url"], allow_redirects=True)

    # Request all facial attributes including emotions, face occlusion, and eye direction
    # Using ["ALL"] to get comprehensive facial analysis including newer attributes
    # Alternative: ["DEFAULT", "EMOTIONS"] for just emotion detection with default attributes
    attributes = ["ALL"]

    retries = 0
    while (retries < 5):
        try:
            xray_recorder.begin_subsegment('## Moderation')
            # Detect moderation labels with recommended confidence threshold
            # MinConfidence=50 is the AWS recommended default for content moderation
            mod_response = rek.detect_moderation_labels(
                Image={
                    'Bytes': r.content
                },
                MinConfidence=50
            )
            xray_recorder.end_subsegment()
            break

        except ClientError as e:
            error_code = e.response['Error']['Code']
            logger.error(f"ClientError in moderation: {error_code} - {str(e)}")
            
            # Handle throttling with exponential backoff
            if error_code in ['ThrottlingException', 'ProvisionedThroughputExceededException']:
                retries = retries + 1
                logger.info(f"Throttled, retry {retries}/5, sleeping: {pow(2, retries) * 0.15}s")
                sleep(pow(2, retries) * 0.15)
                if retries == 5:
                    logger.error("Error: Moderation backoff limit reached")
                    return {'result': 'Fail', 'msg': f"{error_code}: Moderation backoff limit"} 
            else:
                # For other client errors, fail immediately
                logger.error(f"Non-retryable error in moderation: {error_code}")
                return {'result': 'Fail', 'msg': f"{error_code}: {str(e)}"}
                
        except Exception as e:
            logger.error(f"Unexpected error in moderation: {str(e)}")                 
            retries = retries + 1
            logger.info(f"Retry {retries}/5, sleeping: {pow(2, retries) * 0.15}s")
            sleep(pow(2, retries) * 0.15)            
            if retries == 5:
                logger.error("Error: Moderation backoff limit reached")
                return {'result': 'Fail', 'msg': str(e) + " Moderation backoff limit"} 

    # Log moderation model version and content types for observability
    if 'ModerationModelVersion' in mod_response:
        logger.info(f"ModerationModelVersion: {mod_response['ModerationModelVersion']}")
    
    if 'ContentTypes' in mod_response and len(mod_response['ContentTypes']) > 0:
        content_types = [ct.get('Name', 'Unknown') for ct in mod_response['ContentTypes']]
        logger.info(f"ContentTypes detected: {', '.join(content_types)}")

    if len(mod_response["ModerationLabels"]) != 0:
        metrics.set_namespace('TwitterRekognition')
        metrics.put_metric("ImagesModerated", 1, "Count")
        metrics.set_property("RequestId", context.aws_request_id)        
        metrics.set_property("Labels", mod_response["ModerationLabels"])
        
        # Include additional context in metrics
        if 'ModerationModelVersion' in mod_response:
            metrics.set_property("ModerationModelVersion", mod_response['ModerationModelVersion'])
        if 'ContentTypes' in mod_response:
            metrics.set_property("ContentTypes", mod_response['ContentTypes'])
            
        return {'result': 'Moderated' }

    retries = 0
    while (retries < 5):
        try:
            xray_recorder.begin_subsegment('## DetectFaces')            
            # Detect faces with all attributes including emotions
            # This ensures proper emotion detection and returns comprehensive facial analysis
            rek_response = rek.detect_faces(
                Image={"Bytes": r.content},
                Attributes=attributes
            )
            xray_recorder.end_subsegment()
            break

        except ClientError as e:
            error_code = e.response['Error']['Code']
            logger.error(f"ClientError in face detection: {error_code} - {str(e)}")
            
            # Handle throttling with exponential backoff
            if error_code in ['ThrottlingException', 'ProvisionedThroughputExceededException']:
                retries = retries + 1
                logger.info(f"Throttled, retry {retries}/5, sleeping: {pow(2, retries) * 0.15}s")
                sleep(pow(2, retries) * 0.15)
                if retries == 5:
                    logger.error("Error: FaceDetect backoff limit reached")
                    return {'result': 'Fail', 'msg': f"{error_code}: FaceDetect backoff limit"} 
            else:
                # For other client errors, fail immediately
                logger.error(f"Non-retryable error in face detection: {error_code}")
                return {'result': 'Fail', 'msg': f"{error_code}: {str(e)}"}
                
        except Exception as e:
            logger.error(f"Unexpected error in face detection: {str(e)}")                 
            retries = retries + 1
            logger.info(f"Retry {retries}/5, sleeping: {pow(2, retries) * 0.15}s")
            sleep(pow(2, retries) * 0.15)
            if retries == 5:
                logger.error("Error: FaceDetect backoff limit reached")
                return {'result': 'Fail', 'msg': str(e) + " FaceDetect backoff limit"} 

    logger.info(f"FaceDetails: {len(rek_response['FaceDetails'])}")

    if len(rek_response["FaceDetails"]) > 0:
        hdata = {}
        hdata['image_url'] = str(event["image_url"])
        hdata['full_text'] = event['full_text']
        # FaceDetails includes Emotions array with Type and Confidence fields
        # This maintains backward compatibility with processFaces lambda
        hdata['facerecords'] = rek_response["FaceDetails"]
        hdata['tweet_id'] = event["tweet_id"]

        faces_count = len(rek_response["FaceDetails"])
        return {'result': 'Succeed', 'count': str(faces_count), 'data': json.dumps(hdata)}
        
    else:
        logger.error('Unable to recognize any face')
        return {'result': 'Fail', 'msg': 'Unable to recognize face'}