# Run this as a precaution after copying data between databases.
# This can be run at any time if the inceremnter gets corrupted.

from argparse import ArgumentParser
from dlx import DB

parser = ArgumentParser()
parser.add_argument('--connect', required=True, help='MongoDB connection string')
parser.add_argument('--database', help='The database to use, if it differs from the one in the connection string')

def run():
    """Reset database auto-increment counters after copying data between databases"""
    args = parser.parse_args()
    db = DB.connect(args.connect, database=args.database)
    db.reset_incrementers()