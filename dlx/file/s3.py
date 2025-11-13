import boto3

class S3(object):
    """Wrapper around the boto3 s3 client"""
    connected = False
    _bucket = None
    _client = None

    @classmethod
    def connect(cls, *, access_key_id=None, access_key=None, region=
        'us-east-1', bucket):
        """Start a global "connection" to a specific s3 bucket"""
        cls._client = boto3.client(
            's3',
            aws_access_key_id=access_key_id,
            aws_secret_access_key=access_key,
            region_name=region
        )
        cls._bucket = bucket
        cls.connected = True

    @classmethod
    def upload(cls, handle, file_key, mimetype):
        """Uploads a file using a file-like object
        
        Raises
        ------
        botocore.exceptions.ClientError
        """
        if not cls.connected:
            raise RuntimeError("Not connected to S3. Call connect() first.")
        
        cls._client.upload_fileobj(
            handle,
            cls._bucket,
            file_key,
            ExtraArgs={'ContentType': mimetype}
        )