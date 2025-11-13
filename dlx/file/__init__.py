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
    def import_from_path(cls, path, *, identifiers, languages, mimetype, source, filename=None, overwrite=False):
        fh = open(path, 'rb')
        
        return cls.import_from_handle(
            fh, 
            filename=filename, 
            identifiers=identifiers, 
            languages=languages, 
            mimetype=mimetype, 
            source=source,
            overwrite=overwrite
        )

    @classmethod
    def import_from_url(cls, url, *, identifiers, languages, mimetype, source, filename=None, overwrite=False):
        hasher = hashlib.md5()
        fh = TemporaryFile('wb+')
        response = requests.get(url, stream=True)
        
        if response.status_code == 200:
            for chunk in response.iter_content(8192):
                fh.write(chunk)
                
            fh.seek(0)
            
        return cls.import_from_handle(
            fh, 
            filename=filename, 
            identifiers=identifiers, 
            languages=languages, 
            mimetype=mimetype, 
            source=source,
            overwrite=overwrite
        )
        
    @classmethod
    def import_from_binary(cls, data, *, identifiers, languages, mimetype, source, filename=None, overwrite=False):
        return cls.import_from_handle(
            BytesIO(data), 
            filename=filename, 
            identifiers=identifiers, 
            languages=languages, 
            mimetype=mimetype, 
            source=source,
            overwrite=overwrite
    )
        
    @staticmethod
    def encode_fn(identifiers, languages, extension):
        ids = [identifiers] if isinstance(identifiers, str) else identifiers
        langs = [languages] if isinstance(languages, str) else languages
        
        for lang in langs:
            assert ISO6391.codes[lang.lower()]
        
        return '{}-{}.{}'.format(
            '&'.join([idx.translate(str.maketrans(' /[]*:;', '__^^!#%')) for idx in ids]),
            '-'.join([x.upper() for x in langs]),
            extension
        )
            
    ###
    
    @classmethod
    def find(cls, query, *args, **kwargs):
        for doc in DB.files.find(query, *args, **kwargs):
            yield(File(doc))
            
    @classmethod
    def find_one(cls, query, *args, **kwargs):
        doc = DB.files.find_one(query, *args, **kwargs)
        
        if doc:
            return File(doc)
        
    @classmethod
    def from_id(cls, idx):
        return cls.find_one({'_id': idx})
    
    @classmethod
    def find_by_identifier(cls, identifier, language=None, *, case_insensitive=True):
        assert isinstance(identifier, Identifier)
        
        query = {'identifiers': {'$elemMatch': {'type': identifier.type, 'value': identifier.value}}}
        
        if language:
            query['languages'] = language
        
        cln = Collation(locale='en', strength=2) if case_insensitive else None
        
        for f in DB.files.find(query, collation=cln, sort=[('timestamp', DESC)]):
            yield File(f)
        
    @classmethod
    def find_by_identifier_language(cls, identifier, language):
        return cls.find_by_identifier(identifier, language)
        
    @classmethod
    def latest_by_identifier_language(cls, identifier, language):
        return next(cls.find_by_identifier(identifier, language), None)
        
    @classmethod
    def find_by_date(cls, date_from, date_to=None):
        assert isinstance(date_from, datetime)
        
        if date_to:
            assert isinstance(date_to, datetime)
        else:
            date_to = datetime.now(timezone.utc)    
        
        query = {
            '$or': [
                {
                    '$and': [
                        {'timestamp': {'$gte': date_from}},
                        {'timestamp': {'$lt': date_to}}
                    ]
                },
                {
                    '$and': [
                        {'updated': {'$gte': date_from}},
                        {'updated': {'$lt': date_to}}
                    ]
                },
            ]
        }
        
        return cls.find(query)
    @property
    def checksum(self):
        return self.id
        
    def validate(self):
        jsonschema.validate(instance=self.to_dict(), schema=Config.jfile_schema, format_checker=jsonschema.FormatChecker())
        
    def to_bson(self):
        data = SON(
            [
                ('_id', self.id),
                ('filename', self.filename),
                ('identifiers', [SON([('type', idx.type), ('value', idx.value)]) for idx in self.identifiers]),
                ('languages', self.languages),
                ('mimetype', self.mimetype),
                ('size', self.size),
                ('source', self.source),
                ('timestamp', self.timestamp),
                ('uri', self.uri)
            ]
        )
        
        if self.updated:
            data['updated'] = self.updated
            
        return data 
    
    def to_dict(self):
        return self.to_bson().to_dict()
