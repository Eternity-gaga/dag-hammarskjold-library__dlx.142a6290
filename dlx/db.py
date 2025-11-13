"""
Provides the DB class for connecting to and accessing the database.
"""

import re, certifi
from pymongo import MongoClient
#from pymongo.errors import OperationFailure, ServerSelectionTimeoutError
from mongomock import MongoClient as MockClient

class DB:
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
    def connect(cls, connection_string, *, database=None, mock=False):
        """Connects to the database and stores database and collection handles
        as class attributes.

        Parameters
        ----------
        param1 : str
            MongoDB connection string.

        *database : str
            The name of the database to use. If not specified, the name will be 
            attempted to be parsed from the connection string.

        Returns
        -------
        pymongo.database.Database
            The database handle automatically gets stored as class attribute 'handle'.

        Raises
        ------
        pymongo.errors.ServerSelectionTimeoutError
            If the server is not found.
        pymongo.errors.AuthenticationFailure
            If the supplied credentials are invalid.
        """
        if mock:
            cls.client = MockClient()
        else:
            cls.client = MongoClient(connection_string, tlsCAFile=certifi.where())
        
        # Parse database name from connection string if not provided
        if database is None:
            match = re.search(r'mongodb(?:.*)\/([^?]+)', connection_string)
            if match:
                database = match.group(1)
            else:
                raise ValueError("Could not parse database name from connection string")
        
        cls.database_name = database
        cls.handle = cls.client[database]
        
        # Set up collection handles
        cls.bibs = cls.handle.bibs
        cls.bib_history = cls.handle.bib_history
        cls.auths = cls.handle.auths
        cls.auth_history = cls.handle.auth_history
        cls.files = cls.handle.files
        
        # Check if this is an Atlas connection
        cls.is_atlas = "mongodb+srv://" in connection_string
        cls.connected = True
        
        return cls.handle

    @classmethod
    def disconnect(cls):
        """Closes the database connection and resets all handles."""
        if cls.client is not None:
            cls.client.close()
        
        # Reset all class attributes
        cls.client = None
        cls.connected = False
        cls.database_name = None
        cls.handle = None
        cls.bibs = None
        cls.bib_history = None
        cls.auths = None
        cls.auth_history = None
        cls.files = None
        cls.config = {}
        cls.is_atlas = False
