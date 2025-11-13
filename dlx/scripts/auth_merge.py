import sys
from time import time
from argparse import ArgumentParser
from dlx import DB
from dlx.marc import Auth

def get_args(**kwargs):
    parser = ArgumentParser()
    parser.add_argument('--connect', required=True, help='MongoDB connection string')
    parser.add_argument('--database', help='The database to use, if it differs from the one in the connection string')
    parser.add_argument('--gaining_id', required=True, type=int)
    parser.add_argument('--losing_id', required=True, type=int)
    parser.add_argument('--user', required=True)
    parser.add_argument('--skip_prompt', action='store_true', help='skip prompt for confirmation before merging')

    # if run as function convert args to sys.argv
    if kwargs:
        prompt = kwargs.pop('skip_prompt')
        sys.argv[1:] = [f'--{key}={val}' for key, val in kwargs.items()]
        if prompt: sys.argv.append('--skip_prompt')

    return parser.parse_args()
  
def run(**kwargs):
    """TODO: Implement this function"""
    args = get_args(**kwargs)
    
    # Connect to database
    DB.connect(args.connect, database=args.database)
    
    # Get the authority records
    gaining = Auth.find_one(id=args.gaining_id)
    losing = Auth.find_one(id=args.losing_id)
    
    if not gaining:
        raise ValueError(f"Gaining authority record {args.gaining_id} not found")
    if not losing:
        raise ValueError(f"Losing authority record {args.losing_id} not found")
    
    # Confirm with user unless skipped
    if not args.skip_prompt:
        print(f"About to merge authority record {args.losing_id} into {args.gaining_id}")
        response = input("Continue? (y/n): ").strip().lower()
        if response != 'y':
            print("Aborted")
            return
    
    try:
        # Perform the merge
        timestamp = int(time())
        gaining.merge(losing, user=args.user, timestamp=timestamp)
        print(f"Successfully merged {args.losing_id} into {args.gaining_id}")
    except Exception as e:
        print(f"Error merging authority records: {str(e)}")
        raise

if __name__ == '__main__':
    run()
