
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
    args = parser.parse_args()
    DB.connect(args.connect, database=args.database)
    
    cls = BibSet if args.type == 'bib' else AuthSet
    start = int(args.start) or 0
    end = list(cls.from_query({}, sort=[('_id', -1)], limit=1).records)[0].id if DB.database_name != 'testing' else 1 # doesn't work in the test for some reason
    inc = 10000
    tags = set()
    exclude_fields = [] #list(Config.bib_logical_fields.keys() if args.type == 'bib' else Config.auth_logical_fields.keys())
    exclude_fields += ['words', 'text']

    # auth cache
    Auth.build_cache()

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