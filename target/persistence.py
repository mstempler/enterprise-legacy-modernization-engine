import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from decimal import Decimal

class PostgreSQLPersistence:
    def __init__(self, database_url):
        self.database_url = database_url

    async def connect(self):
        self.connection = await psycopg.connect(self.database_url, row_factory=dict_row)
        self.cursor = self.connection.cursor()

    async def close(self):
        if self.cursor:
            await self.cursor.close()
        if self.connection:
            await self.connection.close()

    async def customer_lookup(self, customer_id):
        query = sql.SQL("SELECT * FROM modern.customer WHERE customer_id = %s")
        await self.cursor.execute(query, (customer_id,))
        return await self.cursor.fetchone()

    async def customer_creation(self, customer_id, full_name, street, city, state_cd, zip_code, phone):
        query = sql.SQL("INSERT INTO modern.customer (customer_id, full_name, street, city, state_cd, zip_code, phone, active_cd, row_version) VALUES (%s, %s, %s, %s, %s, %s, %s, 'Y', 1)")
        await self.cursor.execute(query, (customer_id, full_name, street, city, state_cd, zip_code, phone))
        await self.connection.commit()

    async def customer_update(self, customer_id, full_name, street, city, state_cd, zip_code, phone, row_version):
        query = sql.SQL("UPDATE modern.customer SET full_name = %s, street = %s, city = %s, state_cd = %s, zip_code = %s, phone = %s, row_version = row_version + 1 WHERE customer_id = %s AND row_version = %s")
        await self.cursor.execute(query, (full_name, street, city, state_cd, zip_code, phone, customer_id, row_version))
        await self.connection.commit()

    async def customer_retirement(self, customer_id):
        query = sql.SQL("UPDATE modern.customer SET active_cd = 'N', row_version = row_version + 1 WHERE customer_id = %s AND active_cd = 'Y'")
        await self.cursor.execute(query, (customer_id,))
        await self.connection.commit()

    async def delinquent_account_lookup(self):
        query = sql.SQL("SELECT * FROM modern.card_account WHERE current_balance > minimum_due")
        await self.cursor.execute(query)
        return await self.cursor.fetchall()

    async def keyset_pagination(self, last_customer_id, limit):
        query = sql.SQL("SELECT * FROM modern.customer WHERE customer_id > %s ORDER BY customer_id LIMIT %s")
        await self.cursor.execute(query, (last_customer_id, limit))
        return await self.cursor.fetchall()

    async def collection_root_lookup(self, account_id):
        query = sql.SQL("SELECT * FROM modern.collection_root WHERE account_id = %s")
        await self.cursor.execute(query, (account_id,))
        return await self.cursor.fetchone()

    async def collection_event_retrieval(self, account_id):
        query = sql.SQL("SELECT * FROM modern.collection_event WHERE account_id = %s ORDER BY event_date, event_sequence")
        await self.cursor.execute(query, (account_id,))
        return await self.cursor.fetchall()
