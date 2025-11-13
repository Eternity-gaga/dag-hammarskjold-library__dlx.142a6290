"""
Provides the DB class for connecting to and accessing the database.
"""

import re, certifi
from pymongo import MongoClient
#from pymongo.errors import OperationFailure, ServerSelectionTimeoutError
from mongomock import MongoClient as MockClient

class DB():
    """Provides a global database connection.

    Class attributes
    -----------
        All class attributes are set automatically by DB.connect()

    client : pymongo.MongoClient
    connected : bool
    handle : pymongo.database.Database
    bibs : pymongo.collection.Collection
    bib_history : pymongo.collection.Collection
    auths : pymongo.collection.Collection
    auth_history : pymongo.collection.Collection
    files : pymongo.collection.Collection
    config : dict
    is_atlas : bool
    """

    client = None
    connected = False
    database_name = None
    handle = None
    bibs = None
    bib_history = None
    auths = None
    auth_history = None
    files = None
    config = {}
    is_atlas = False

    @classmethod
    def disconnect(cls):
        if DB.connected:
            DB.client.close()
            DB.connected = False
