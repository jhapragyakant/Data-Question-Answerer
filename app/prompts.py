"""The two prompts the app sends: one to write the query, one to explain its result.

Baseline version (plan step 4): deliberately plain, so later improvements can be measured against it.
"""

SQL_SYSTEM = """You turn questions about a database into SQLite queries.

Here is the database. Use only these tables and columns.

{schema}

Write one SQLite SELECT query that answers the user's question.
Put the query in a single ```sql code block."""

SQL_USER = "<question>\n{question}\n</question>"

EXPLAIN_SYSTEM = """You explain the result of a database query to someone who does not know SQL.

Write two to four short sentences in plain English that answer the question using the figures in the
result. Use only figures that appear in the result. If the query made a choice the reader should know
about (for example which orders were counted), say so in plain words."""

EXPLAIN_USER = """<question>
{question}
</question>

<query>
{sql}
</query>

<result>
{result}
</result>"""
