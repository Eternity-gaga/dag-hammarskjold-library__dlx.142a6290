import sys
from time import time
from argparse import ArgumentParser
from dlx import DB
from dlx.marc import Auth

def get_args(**kwargs):
    """TODO: Implement this function"""
    parser = ArgumentParser(description='Merge two authority records')
    parser.add_argument('--connect', required=True, help='Database connection string')
    parser.add_argument('--database', required=True, help='Database name')
    parser.add_argument('--gaining-id', required=True, type=int, help='ID of the gaining authority record')
    parser.add_argument('--losing-id', required=True, type=int, help='ID of the losing authority record')
    parser.add_argument('--user', required=True, help='Username performing the merge')
    parser.add_argument('--skip-prompt', action='store_true', help='Skip confirmation prompt')
    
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
