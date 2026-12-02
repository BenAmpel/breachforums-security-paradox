"""
Extract full dataset from BreachForums SQL dump.
Extracts all ~324K user records (not just the 50K sample).
"""

import os
import sys
import re
import pandas as pd
from pathlib import Path
from collections import defaultdict


def parse_sql_schema(sql_path):
    """Parse CREATE TABLE statements and extract column names from INSERT statements."""
    tables = {}
    
    with open(sql_path, 'r', encoding='utf-8', errors='ignore') as f:
        for line in f:
            # First, try to get columns from INSERT statements (more reliable)
            insert_match = re.search(r'INSERT INTO `([^`]+)`\s*\(([^)]+)\)', line, re.IGNORECASE)
            if insert_match:
                table_name = insert_match.group(1)
                if table_name not in tables:
                    # Extract column names from the INSERT statement
                    cols_str = insert_match.group(2)
                    columns = [col.strip().strip('`').strip("'").strip('"') for col in cols_str.split(',')]
                    tables[table_name] = columns
                    break  # Get first INSERT to extract schema
    
    return tables

def count_inserts(sql_path):
    """Count INSERT statements for each table."""
    table_counts = defaultdict(int)
    
    with open(sql_path, 'r', encoding='utf-8', errors='ignore') as f:
        for line in f:
            if line.upper().startswith('INSERT INTO'):
                match = re.search(r'INSERT INTO `([^`]+)`', line, re.IGNORECASE)
                if match:
                    table_counts[match.group(1)] += 1
    
    return dict(table_counts)

def parse_row_values(row_str):
    """Parse a single row's comma-separated values, handling quoted strings."""
    values = []
    current = ""
    in_quotes = False
    quote_char = None
    i = 0
    
    while i < len(row_str):
        char = row_str[i]
        # Handle escaped characters
        if char == '\\' and i + 1 < len(row_str):
            current += char + row_str[i + 1]
            i += 2
            continue
        
        if char in ("'", '"') and not in_quotes:
            in_quotes = True
            quote_char = char
            current += char
        elif char == quote_char and in_quotes:
            in_quotes = False
            current += char
            quote_char = None
        elif char == ',' and not in_quotes:
            # Extract value
            val = current.strip()
            # Remove surrounding quotes
            if val.startswith("'") and val.endswith("'"):
                val = val[1:-1]
            elif val.startswith('"') and val.endswith('"'):
                val = val[1:-1]
            # Unescape
            val = val.replace("\\'", "'").replace('\\"', '"').replace('\\\\', '\\')
            values.append(val)
            current = ""
        else:
            current += char
        i += 1
    
    # Add last value
    if current.strip():
        val = current.strip()
        if val.startswith("'") and val.endswith("'"):
            val = val[1:-1]
        elif val.startswith('"') and val.endswith('"'):
            val = val[1:-1]
        val = val.replace("\\'", "'").replace('\\"', '"').replace('\\\\', '\\')
        values.append(val)
    
    return values

def process_insert_values(values_str, users_list, max_rows_limit=None):
    """Process VALUES portion of an INSERT statement and add rows to users_list."""
    values_str = values_str.strip().rstrip(';').strip()
    
    # Split rows by tracking parentheses depth, ignoring quoted content
    current_row = ""
    paren_depth = 0
    in_quotes = False
    quote_char = None
    i = 0
    
    while i < len(values_str):
        if max_rows_limit and len(users_list) >= max_rows_limit:
            break
            
        char = values_str[i]
        
        # Handle escaped characters
        if char == '\\' and i + 1 < len(values_str):
            current_row += char + values_str[i + 1]
            i += 2
            continue
        
        # Track quotes
        if char in ("'", '"') and (i == 0 or values_str[i-1] != '\\'):
            if not in_quotes:
                in_quotes = True
                quote_char = char
            elif char == quote_char:
                in_quotes = False
                quote_char = None
            current_row += char
        elif char == '(' and not in_quotes:
            paren_depth += 1
            if paren_depth == 1:
                current_row = ""  # Start new row
            else:
                current_row += char
        elif char == ')' and not in_quotes:
            paren_depth -= 1
            if paren_depth == 0:
                # We found a complete row
                row_str = current_row.strip()
                if row_str:
                    values = parse_row_values(row_str)
                    if values and len(values) > 0:
                        users_list.append(values)
                current_row = ""
                # Skip comma and whitespace after )
                while i + 1 < len(values_str) and values_str[i+1] in (',', ' ', '\n', '\r', '\t'):
                    i += 1
            else:
                current_row += char
        else:
            current_row += char
        i += 1
    
    return len(users_list)

def extract_full_dataset(sql_path, users_table=None, max_rows=None, output_path=None):
    """
    Extract full dataset from SQL file.
    
    Parameters:
    -----------
    sql_path : str
        Path to the SQL dump file
    users_table : str, optional
        Name of the users table. If None, will auto-detect.
    max_rows : int, optional
        Maximum number of rows to extract. If None, extract all rows.
    output_path : str, optional
        Path to save the extracted DataFrame as CSV/parquet. If None, just return DataFrame.
    
    Returns:
    --------
    pd.DataFrame
        DataFrame containing all user records
    """
    print(f"Loading SQL schema...")
    tables = parse_sql_schema(sql_path)
    insert_counts = count_inserts(sql_path)
    
    # Find users table if not specified
    if not users_table:
        for table_name in insert_counts.keys():
            if 'user' in table_name.lower() and 'users' in table_name.lower():
                users_table = table_name
                break
        
        if not users_table:
            for table_name in insert_counts.keys():
                if 'user' in table_name.lower():
                    users_table = table_name
                    break
    
    if not users_table:
        raise ValueError("Could not find users table in SQL file")
    
    print(f"Extracting data from table: {users_table}")
    columns = tables.get(users_table, [])
    if not columns:
        raise ValueError(f"Could not find columns for table {users_table}")
    
    print(f"Columns in table: {len(columns)} columns")
    if len(columns) <= 15:
        print(f"  {', '.join(columns)}")
    else:
        print(f"  {', '.join(columns[:15])}... (+{len(columns)-15} more)")
    
    users = []
    
    # Process file in a streaming fashion
    print(f"\nProcessing SQL file...")
    print("This may take several minutes for large files...")
    
    with open(sql_path, 'r', encoding='utf-8', errors='ignore') as f:
        current_insert = []
        in_insert = False
        insert_statements_processed = 0
        
        for line_num, line in enumerate(f):
            if max_rows and len(users) >= max_rows:
                break
                
            if (line_num + 1) % 10000 == 0:
                print(f"  Processed {line_num + 1:,} lines, extracted {len(users):,} rows", end='\r')
            
            line_upper = line.upper().strip()
            
            # Check if this line starts a new INSERT statement
            if line_upper.startswith('INSERT INTO'):
                # If we were processing a previous INSERT, finish it first
                if in_insert and current_insert:
                    insert_stmt = ' '.join(current_insert)
                    values_match = re.search(r'VALUES\s+(.+)', insert_stmt, re.IGNORECASE | re.DOTALL)
                    if values_match:
                        process_insert_values(values_match.group(1), users, max_rows)
                        insert_statements_processed += 1
                
                # Check if this INSERT is for our table
                if users_table in line:
                    in_insert = True
                    current_insert = [line.rstrip()]
                else:
                    in_insert = False
                    current_insert = []
            elif in_insert:
                current_insert.append(line.rstrip())
                # Check if statement ends
                if line.strip().endswith(';'):
                    insert_stmt = ' '.join(current_insert)
                    values_match = re.search(r'VALUES\s+(.+)', insert_stmt, re.IGNORECASE | re.DOTALL)
                    if values_match:
                        process_insert_values(values_match.group(1), users, max_rows)
                        insert_statements_processed += 1
                    current_insert = []
                    in_insert = False
                    if max_rows and len(users) >= max_rows:
                        break
        
        # Process any remaining INSERT statement
        if in_insert and current_insert:
            if not max_rows or len(users) < max_rows:
                insert_stmt = ' '.join(current_insert)
                values_match = re.search(r'VALUES\s+(.+)', insert_stmt, re.IGNORECASE | re.DOTALL)
                if values_match:
                    process_insert_values(values_match.group(1), users, max_rows)
                    insert_statements_processed += 1
    
    print(f"\n\nProcessed {insert_statements_processed:,} INSERT statements")
    print(f"Extracted {len(users):,} rows")
    
    # Create DataFrame
    if users and columns:
        print("\nCreating DataFrame...")
        # Ensure we have matching number of columns
        df_data = []
        for row in users:
            if len(row) >= len(columns):
                df_data.append(row[:len(columns)])
            else:
                # Pad with empty strings
                padded = row + [''] * (len(columns) - len(row))
                df_data.append(padded)
        
        df_users = pd.DataFrame(df_data, columns=columns)
        print(f"DataFrame created: {df_users.shape[0]:,} rows × {df_users.shape[1]} columns")
        
        # Save if output path specified
        if output_path:
            print(f"Saving to {output_path}...")
            if output_path.endswith('.parquet'):
                df_users.to_parquet(output_path, index=False)
            elif output_path.endswith('.csv'):
                df_users.to_csv(output_path, index=False)
            else:
                df_users.to_parquet(output_path + '.parquet', index=False)
            print("Saved!")
        
        return df_users
    
    return pd.DataFrame()

if __name__ == "__main__":
    # Usage: python extract_full_dataset.py <databoose.sql> [output.parquet]
    # You must supply the SQL dump yourself. It is not distributed with this repository.
    if len(sys.argv) < 2:
        sys.exit("usage: python extract_full_dataset.py <databoose.sql> [output.parquet]")
    sql_path = Path(sys.argv[1])
    output_path = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).parent / "data" / "users_full.parquet"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Extract full dataset (no max_rows limit for full extraction)
    df_users = extract_full_dataset(
        sql_path=str(sql_path),
        max_rows=None,  # Extract all rows
        output_path=str(output_path)
    )

    print("\n" + "="*60)
    print("Extraction Summary")
    print("="*60)
    print(f"Total users extracted: {len(df_users):,}")
    print(f"Total columns: {len(df_users.columns)}")
    print(f"File saved to: {output_path}")
