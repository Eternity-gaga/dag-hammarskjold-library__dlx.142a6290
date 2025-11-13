
# This script (re)builds the text index collections.
# This can take a large amount of time. If necessary, use the --start parameter
# to stop the script and start from where you left off.
# This can be run at any time, even if the fields are already built, without 
# detriment to the data.

import sys, os, time, re
from copy import deepcopy
from collections import Counter
from pymongo import UpdateOne, ReplaceOne, InsertOne
from argparse import ArgumentParser
from dlx import DB, Config
from dlx.marc import BibSet, AuthSet, Auth
from dlx.util import Tokenizer
from bson import Regex

parser = ArgumentParser()
parser.add_argument('--connect', required=True, help='MongoDB connection string')
parser.add_argument('--database', help='The database to use, if it differs from the one in the connection string')
parser.add_argument('--type', required=True, choices=['bib', 'auth'])
parser.add_argument('--start', default=0)

def run():
    """TODO: Implement this function"""
    args = parser.parse_args()
    
    # Set up database connection
    Config.connect(args.connect, args.database)
    
    # Determine which collection to process
    collection = DB.bibs if args.type == 'bib' else DB.auths
    
    # Get total count of records
    total = collection.count_documents({})
    start = int(args.start)
    
    print(f'Processing {total - start} {args.type} records (starting from {start})')
    
    # Process records in batches
    batch_size = 1000
    processed = 0
    
    for i in range(start, total, batch_size):
        batch_end = min(i + batch_size, total)
        
        if args.type == 'bib':
            bibs = BibSet.from_ids(range(i, batch_end))
            bibs.index_text()
        else:
            auths = AuthSet.from_ids(range(i, batch_end))
            auths.index_text()
            
        processed += batch_end - i
        print(f'Processed {processed} of {total - start} records ({int(processed/(total - start)*100)}%)')
    
    print('Indexing complete')

def build_text_cache(type, skip, limit):
    # not in use. uses too much memory

    col = DB.bibs if type == 'bib' else DB.auths
    text_cache = {}
    range_match = {"$and": [{"_id": {"$gte": skip}}, {"_id": {"$lte": limit}}]}

    result = col.aggregate(
        [
            {"$skip": skip},
            {"$limit": limit},
            {"$project": {"data": {"$objectToArray": "$$ROOT"}}},
            {"$project": {"data": "$data.k"}},
            {"$unwind": "$data"},
            {"$group": {"_id": None, "keys": {"$addToSet": "$data"}}},
        ]
    )

    tags = filter(lambda x: re.match('\d{3}', x), list(result)[0]['keys'])

    for tag in sorted(tags):
        if tag in ('949', '998', '999'):
            continue

        tag_col = DB.handle[f'_index_{tag}']

        print(tag + ' ', end='', flush=True)

        for doc in tag_col.find({}, skip=skip, limit=limit):
            text_cache.setdefault(tag, {})
            text_cache[tag].setdefault(doc['_id'], {})
            text_cache[tag][doc['_id']]['subfields'] = doc.get('subfields')

    print('\n')

    return text_cache

if __name__ == '__main__':
    run()