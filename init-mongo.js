db = db.getSiblingDB('goodbooks');

db.createUser({
  user: 'goodbooks_user',
  pwd: 'goodbooks_pass',
  roles: [
    {
      role: 'readWrite',
      db: 'goodbooks',
    },
  ],
});

db.createCollection('books');
db.createCollection('ratings');
db.createCollection('tags');
db.createCollection('book_tags');
db.createCollection('to_read');

print('GoodBooks database initialized successfully');