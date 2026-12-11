import pymongo
import pandas
import streamlit
import plotly
print('pymongo :', pymongo.version)
print('pandas :', pandas.__version__)
print('streamlit :', streamlit.__version__)
print('plotly :', plotly.__version__)
client = pymongo.MongoClient('mongodb://localhost:27017', serverSelectionTimeoutMS=5000)
print('MongoDB answered:', client.admin.command('ping'))
