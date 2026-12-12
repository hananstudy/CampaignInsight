
'''config.py - settings shared by every script of the project.'''
from pymongo import MongoClient


MONGO_URI = 'mongodb://localhost:27017'
DB_NAME = 'campaigninsight'
CHANNELS = ['email', 'social', 'web']


def get_db(uri=MONGO_URI, db_name=DB_NAME):
    '''Connect to MongoDB and return the database object.
    Fails after 5 seconds with a clear error if MongoDB is not running.'''
    client = MongoClient(uri, serverSelectionTimeoutMS=5000)
    client.admin.command('ping')
    return client[db_name]
