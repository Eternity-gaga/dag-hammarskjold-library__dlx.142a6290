# This script (re)builds the logical fields and browse indexes in the database. 
# Run time is approx 15 minutes at this time. This can be run at any time, even 
# if the fields are already built, without detriment to the data.

import sys
from collections import Counter
from bson import Regex
from pymongo import UpdateOne, ASCENDING as ASC, DESCENDING as DESC
from argparse import ArgumentParser
from dlx import DB, Config
from dlx.marc import BibSet, Bib, AuthSet, Auth, Query
from dlx.util import Tokenizer

parser = ArgumentParser()
parser.add_argument('--connect', required=True, help='MongoDB connection string')
parser.add_argument('--database', help='The database to use, if it differs from the one in the connection string')
parser.add_argument('--type', required=True, choices=['bib', 'auth'])
parser.add_argument('--start', default=0)
parser.add_argument('--fields', help='Only build these fields', nargs='+')
  
def run():
    args = parser.parse_args()
    
    if DB.database_name == 'testing':
        # DB is already connected to by the test suite
        pass
    else:
        DB.connect(args.connect, database=args.database)

    print('building auth cache...')
    Auth.build_cache()
    build_logical_fields(args)
    #build_auth_controlled_logical_fields(args) # disabled
    
    if args.type == 'auth':
        calculate_auth_use()

    return True

def build_logical_fields(args):
    cls = BibSet if args.type == 'bib' else AuthSet
    auth_controlled = Config.bib_authority_controlled if cls == BibSet else Config.auth_authority_controlled
    logical_fields = Config.bib_logical_fields if cls == BibSet else Config.auth_logical_fields
    tags, names = [], []

    for field, d in list(logical_fields.items()):
        #if field not in auth_controlled: #Config.auth_controlled_bib_logical_fields():
        #    tags += list(d.keys())
        #    names.append(field)

        if args.fields and field not in args.fields:
            continue

        tags += list(d.keys()) + (Config.bib_type_map_tags() if cls == BibSet else Config.auth_type_map_tags())
        names.append(field)

    names.append('_record_type')            
    names = set(names)
    tags = set(tags)
    
    print(f'building {list(names)}')
    
    c = r = start = int(args.start)
    inc = 1000
    query = {}
    end = cls().handle.estimated_document_count() #cls.from_query(query).count
    status = ''
    
    for i in range(start, end, inc):
        updates, browse_updates = [], {}
        
        for record in cls.from_query(query, sort=[('_id', DESC)], skip=i, limit=inc, projection=dict.fromkeys(tags, 1), collation=None):
            for field, values in record.logical_fields(*list(names)).items():
                updates.append(UpdateOne({'_id': record.id}, {'$set': {field: values}}))
                browse_updates.setdefault(field, [])

                for val in values:
                    scrubbed = Tokenizer.scrub(val)
                    words = Tokenizer.tokenize(scrubbed)
                    count = Counter(words)

                    browse_updates[field].append(
                        UpdateOne(
                            {'_id': val}, 
                            {
                                '$set': {
                                    'text': f' {scrubbed} ', # leading and trailing space added to help with matching
                                    'words': list(count.keys()),
                                },
                                '$unset': {'word_count': ''},
                                '$addToSet': {'_record_type': {'$each': [record.logical_fields().get('_record_type')[0], args.type]}}
                            },
                            upsert=True
                        )
                    )
            
            backspace = '\b' * len(status)
            r += 1
            status = f'{r} / {end}'
            print(backspace + status, end='', flush=True)

        if updates:
            cls().handle.bulk_write(updates, ordered=False)
            c += len(updates)
                
        if browse_updates:
            for field in logical_fields:
                if field in browse_updates:
                    DB.handle[f'_index_{field}'].bulk_write(list(browse_updates[field]), ordered=False)

    print(f'\nupdated {c} logical fields')

def build_auth_controlled_logical_fields(args):
    """Build authority-controlled logical fields for either bib or auth records"""
    cls = BibSet if args.type == 'bib' else AuthSet
    auth_controlled = Config.bib_authority_controlled if cls == BibSet else Config.auth_authority_controlled
    logical_fields = Config.bib_logical_fields if cls == BibSet else Config.auth_logical_fields
    
    # Only process fields that are authority-controlled
    names = [field for field in auth_controlled if not args.fields or field in args.fields]
    if not names:
        return
        
    tags = []
    for field in names:
        tags += list(logical_fields[field].keys())
    tags = set(tags)
    
    print(f'building auth-controlled {names}')
    
    c = r = start = int(args.start)
    inc = 1000
    query = {}
    end = cls().handle.estimated_document_count()
    status = ''
    
    for i in range(start, end, inc):
        updates, browse_updates = [], {}
        
        for record in cls.from_query(query, sort=[('_id', DESC)], skip=i, limit=inc, projection=dict.fromkeys(tags, 1), collation=None):
            for field, values in record.logical_fields(*names).items():
                updates.append(UpdateOne({'_id': record.id}, {'$set': {field: values}}))
                browse_updates.setdefault(field, [])

                for val in values:
                    scrubbed = Tokenizer.scrub(val)
                    words = Tokenizer.tokenize(scrubbed)
                    count = Counter(words)

                    browse_updates[field].append(
                        UpdateOne(
                            {'_id': val}, 
                            {
                                '$set': {
                                    'text': f' {scrubbed} ',
                                    'words': list(count.keys()),
                                },
                                '$unset': {'word_count': ''},
                                '$addToSet': {'_record_type': {'$each': [record.logical_fields().get('_record_type')[0], args.type]}}
                            },
                            upsert=True
                        )
                    )
            
            backspace = '\b' * len(status)
            r += 1
            status = f'{r} / {end}'
            print(backspace + status, end='', flush=True)

        if updates:
            cls().handle.bulk_write(updates, ordered=False)
            c += len(updates)
                
        if browse_updates:
            for field in names:
                if field in browse_updates:
                    DB.handle[f'_index_{field}'].bulk_write(list(browse_updates[field]), ordered=False)

    print(f'\nupdated {c} authority-controlled logical fields')
    
def calculate_auth_use():
    print('calculating auth usage')
    
    count = {}
    
    for tag in Config.bib_authority_controlled.keys():
        results = DB.bibs.aggregate(
            [
                {'$unwind': f'${tag}'},
                {'$unwind': f'${tag}.subfields'},
                {'$group': {'_id' : f'${tag}.subfields.xref', 'count': {'$sum': 1}}},
            ]
        )
        
        i = 0
        
        for r in results:
            xref = r['_id']
            count.setdefault(xref, 0)
            count[xref] += r['count']
            i += 1
        
        print(f'counted {i} xrefs for tag {tag}')
        
    print('updating the database...')
    
    updates, inc = [], 50000
        
    for auth_id, count in count.items():
        updates.append(UpdateOne({'_id': auth_id}, {'$set': {'bib_use_count': count}}))
    
    for start in range(0, len(updates), inc):
        DB.auths.bulk_write(updates[start:start+inc])
        print('\b' *  (len(str(start-inc)) + len(str(len(updates))) + 3) + str(start) + f' / {len(updates)}', end='', flush=True)

###

if __name__ == '__main__':
    run()