import os, requests, hashlib
from datetime import datetime, timezone
from io import BytesIO
from json import dumps
from tempfile import TemporaryFile, SpooledTemporaryFile
import jsonschema
from bson import SON
from pymongo import ASCENDING as ASC, DESCENDING as DESC
from pymongo.collation import Collation
from dlx import Config, DB
from dlx.util import ISO6391
from dlx.file.s3 import S3

###

class FileExists(Exception):
    def __init__(self, message=None):
        super().__init__(message or 'File already exists')
    
class FileExistsConflict(FileExists):
    def __init__(self):
        self.message = 'File {} already exists but with different {}: {} - {}'.format(
            self.checksum,
            self.desc,
            [x.to_str() for x in self.existing_identifiers],
            self.existing_languages
        )
        
        super().__init__(self.message)
    
class FileExistsIdentifierConflict(FileExistsConflict):    
    def __init__(self, checksum, existing_identifiers, existing_languages):
        self.checksum = checksum
        self.desc = 'identifiers'
        self.existing_identifiers = existing_identifiers
        self.existing_languages = existing_languages
        
        super().__init__()

class FileExistsLanguageConflict(FileExistsConflict):    
    def __init__(self, checksum, existing_identifiers, existing_languages):
        self.checksum = checksum
        self.desc = 'languages'
        self.existing_identifiers = existing_identifiers
        self.existing_languages = existing_languages
        
        super().__init__()

###
    
class Identifier(object):
    '''Class for standardizing content identifiers'''
    
    def __init__(self, identifier_type, value):
        self.type = identifier_type
        self.value = str(value)
        
    def __eq__(self, other):
        if self.type == other.type and self.value.lower() == other.value.lower():
            return True
        else:
            return False
        
    def to_dict(self):
        return {'type': self.type, 'value': self.value}
        
    def to_str(self):
        return str({'type': self.type, 'value': self.value})

class File(object):

    @classmethod
    def import_from_path(cls, path, *, identifiers, languages, mimetype,
        source, filename=None, overwrite=False):
        """Import a file from a local filesystem path"""
        with open(path, 'rb') as f:
            return cls.import_from_handle(
                f,
                identifiers=identifiers,
                languages=languages,
                mimetype=mimetype,
                source=source,
                filename=filename or os.path.basename(path),
                overwrite=overwrite
            )

    @classmethod
    def import_from_url(cls, url, *, identifiers, languages, mimetype,
        source, filename=None, overwrite=False):
        """Import a file from a URL"""
        response = requests.get(url, stream=True)
        response.raise_for_status()
        
        with BytesIO() as buffer:
            for chunk in response.iter_content(chunk_size=8192):
                buffer.write(chunk)
            buffer.seek(0)
            return cls.import_from_handle(
                buffer,
                identifiers=identifiers,
                languages=languages,
                mimetype=mimetype,
                source=source,
                filename=filename or os.path.basename(url),
                overwrite=overwrite
            )

    @classmethod
    def import_from_binary(cls, data, *, identifiers, languages, mimetype,
        source, filename=None, overwrite=False):
        """Import a file from binary data"""
        with BytesIO(data) as handle:
            return cls.import_from_handle(
                handle,
                identifiers=identifiers,
                languages=languages,
                mimetype=mimetype,
                source=source,
                filename=filename,
                overwrite=overwrite
            )

    @classmethod
    def import_from_handle(cls, handle, *, identifiers, languages, mimetype,
        source, filename=None, overwrite=False):
        """Import a file using a file-like object"""
        # Calculate checksum
        md5 = hashlib.md5()
        handle.seek(0)
        
        # Use a temporary file to avoid reading the handle multiple times
        with SpooledTemporaryFile() as temp:
            while True:
                chunk = handle.read(8192)
                if not chunk:
                    break
                md5.update(chunk)
                temp.write(chunk)
            
            checksum = md5.hexdigest()
            temp.seek(0)
            
            # Check for existing file
            if not overwrite:
                cls._check_file_exists(checksum, identifiers, languages)
            
            # Upload to S3
            s3 = S3()
            s3.upload_fileobj(
                temp,
                checksum,
                mimetype,
                filename
            )
            
            # Store metadata
            doc = {
                '_id': checksum,
                'identifiers': [i.to_dict() for i in identifiers],
                'languages': languages,
                'mimetype': mimetype,
                'source': source,
                'filename': filename,
                'created': datetime.now(timezone.utc)
            }
            
            DB.files.insert_one(doc)
            
            return checksum

    @staticmethod
    def _check_file_exists(checksum, identifiers, languages):
        """Check if file exists with same checksum but different metadata"""
        existing = DB.files.find_one({'_id': checksum})
        
        if not existing:
            return
            
        existing_ids = [Identifier(i['type'], i['value']) for i in existing['identifiers']]
        existing_langs = existing['languages']
        
        if set(identifiers) != set(existing_ids):
            raise FileExistsIdentifierConflict(checksum, existing_ids, existing_langs)
            
        if set(languages) != set(existing_langs):
            raise FileExistsLanguageConflict(checksum, existing_ids, existing_langs)
            
        raise FileExists()

    @staticmethod
    def encode_fn(identifiers, languages, extension):
        """Generate a filename from identifiers and languages"""
        primary_id = next((i for i in identifiers if i.type == 'primary'), identifiers[0])
        lang_str = '-'.join(sorted(languages))
        return f"{primary_id.value}_{lang_str}.{extension}"

    @classmethod
    def find(cls, query, *args, **kwargs):
        """Find files matching query"""
        cursor = DB.files.find(query, *args, **kwargs)
        return [cls(doc) for doc in cursor]

    @classmethod
    def find_one(cls, query, *args, **kwargs):
        """Find one file matching query"""
        doc = DB.files.find_one(query, *args, **kwargs)
        return cls(doc) if doc else None

    @classmethod
    def from_id(cls, idx):
        """Get file by checksum ID"""
        return cls.find_one({'_id': idx})

    @classmethod
    def find_by_identifier(cls, identifier, language=None, *,
        case_insensitive=True):
        """Find files by identifier"""
        query = {'identifiers.value': identifier.value}
        
        if case_insensitive:
            query['identifiers.value'] = {'$regex': f'^{identifier.value}$', '$options': 'i'}
            
        if language:
            query['languages'] = language
            
        return cls.find(query)

    @classmethod
    def find_by_identifier_language(cls, identifier, language):
        """Find files by identifier and language"""
        return cls.find({
            'identifiers.value': identifier.value,
            'languages': language
        })

    @classmethod
    def latest_by_identifier_language(cls, identifier, language):
        """Get most recent file by identifier and language"""
        return cls.find_one({
            'identifiers.value': identifier.value,
            'languages': language
        }, sort=[('created', DESC)])

    @classmethod
    def find_by_date(cls, date_from, date_to=None):
        """Find files created between dates"""
        query = {'created': {'$gte': date_from}}
        if date_to:
            query['created']['$lte'] = date_to
        return cls.find(query)

    def __init__(self, doc):
        """Initialize from database document"""
        self.doc = doc

    @property
    def checksum(self):
        """Get file checksum"""
        return self.doc['_id']

    def validate(self):
        """Validate document structure"""
        schema = {
            'type': 'object',
            'properties': {
                '_id': {'type': 'string'},
                'identifiers': {
                    'type': 'array',
                    'items': {
                        'type': 'object',
                        'properties': {
                            'type': {'type': 'string'},
                            'value': {'type': 'string'}
                        },
                        'required': ['type', 'value']
                    }
                },
                'languages': {
                    'type': 'array',
                    'items': {'type': 'string'}
                },
                'mimetype': {'type': 'string'},
                'source': {'type': 'string'},
                'filename': {'type': ['string', 'null']},
                'created': {'type': 'string', 'format': 'date-time'}
            },
            'required': ['_id', 'identifiers', 'languages', 'mimetype', 'source', 'created']
        }
        
        jsonschema.validate(self.doc, schema)
        
        for lang in self.doc['languages']:
            if not ISO6391.validate(lang):
                raise ValueError(f'Invalid language code: {lang}')

    def commit(self):
        """Save changes to database"""
        self.validate()
        DB.files.replace_one({'_id': self.checksum}, self.doc)

    def to_bson(self):
        """Convert to BSON format"""
        return SON(self.doc)

    def to_dict(self):
        """Convert to dictionary"""
        return dict(self.doc)
