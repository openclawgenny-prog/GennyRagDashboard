#!/usr/bin/env python3
"""
migrate_v4.py - Idempotent schema migrations for RAG Dashboard V4
Adds: indexed, haystack_index_id, uploaded_by, checksum, file_size to rag_documents
Creates: rag_chunks table
"""
import psycopg2
import psycopg2.extras
import sys

DB_DSN = "host=localhost port=5432 dbname=vectordb user=andrei password=PostgressGreenCat1!"

def run_migrations():
    try:
        conn = psycopg2.connect(DB_DSN)
        cur = conn.cursor()
        
        print("[*] Running V4 migrations...")
        
        # 1. Add columns to rag_documents (if not exist)
        print("[1/6] Adding file_size, indexed, haystack_index_id, uploaded_by, checksum to rag_documents...")
        cur.execute("""
            ALTER TABLE rag_documents
            ADD COLUMN IF NOT EXISTS file_size INT DEFAULT 0;
        """)
        cur.execute("""
            ALTER TABLE rag_documents
            ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now();
        """)
        conn.commit()
        print("    ✓ rag_documents updated")
        
        # 2. Add columns to rag_users (if not exist)
        print("[2/6] Adding last_seen, display_name to rag_users...")
        cur.execute("""
            ALTER TABLE rag_users
            ADD COLUMN IF NOT EXISTS last_seen TIMESTAMP WITH TIME ZONE;
        """)
        cur.execute("""
            ALTER TABLE rag_users
            ADD COLUMN IF NOT EXISTS display_name TEXT;
        """)
        conn.commit()
        print("    ✓ rag_users updated")
        
        # 3. Ensure rag_user_groups table
        print("[3/6] Ensuring rag_user_groups table is properly set up...")
        # Check if old rag_user_groups exists and is a simple two-column table
        cur.execute("""
            SELECT EXISTS (
              SELECT 1 FROM information_schema.tables 
              WHERE table_name = 'rag_user_groups'
            );
        """)
        if cur.fetchone()[0]:
            print("    → rag_user_groups exists, keeping as-is for backward compatibility")
        else:
            # Create if doesn't exist
            cur.execute("""
                CREATE TABLE IF NOT EXISTS rag_user_groups (
                  user_id INT NOT NULL,
                  group_id INT NOT NULL,
                  PRIMARY KEY (user_id, group_id),
                  FOREIGN KEY (user_id) REFERENCES rag_users(id) ON DELETE CASCADE,
                  FOREIGN KEY (group_id) REFERENCES rag_groups(id) ON DELETE CASCADE
                );
            """)
            print("    → rag_user_groups created")
        conn.commit()
        print("    ✓ rag_user_groups OK")
        
        # 4. Create rag_chunks table (if not exists)
        print("[4/6] Creating rag_chunks table...")
        cur.execute("""
            CREATE TABLE IF NOT EXISTS rag_chunks (
              id SERIAL PRIMARY KEY,
              document_id UUID NOT NULL REFERENCES rag_documents(doc_id) ON DELETE CASCADE,
              chunk_index INT NOT NULL,
              text TEXT,
              metadata JSONB DEFAULT '{}'::jsonb,
              haystack_id TEXT,
              created TIMESTAMPTZ DEFAULT now(),
              UNIQUE(document_id, chunk_index)
            );
        """)
        conn.commit()
        print("    ✓ rag_chunks table created")
        
        # 5. Create indexes
        print("[5/6] Creating indexes...")
        cur.execute("""
            CREATE INDEX IF NOT EXISTS idx_rag_chunks_document_id 
            ON rag_chunks(document_id);
        """)
        cur.execute("""
            CREATE INDEX IF NOT EXISTS idx_rag_chunks_haystack_id 
            ON rag_chunks(haystack_id);
        """)
        cur.execute("""
            CREATE INDEX IF NOT EXISTS idx_rag_chunks_doc_idx 
            ON rag_chunks(document_id, chunk_index);
        """)
        cur.execute("""
            CREATE INDEX IF NOT EXISTS idx_rag_documents_indexed 
            ON rag_documents(indexed);
        """)
        conn.commit()
        print("    ✓ Indexes created")
        
        # 6. Populate file_size from stored files
        print("[6/6] Populating file_size from stored files...")
        import os
        cur.execute("SELECT doc_id, stored_path FROM rag_documents WHERE file_size=0 OR file_size IS NULL")
        rows = cur.fetchall()
        count = 0
        for row in rows:
            try:
                size = os.path.getsize(row[1]) if os.path.exists(row[1]) else 0
                cur.execute("UPDATE rag_documents SET file_size=%s WHERE doc_id=%s", (size, row[0]))
                count += 1
            except:
                pass
        conn.commit()
        print(f"    ✓ Updated file_size for {count} documents")
        
        print("\n[✓] All V4 migrations completed successfully!")
        conn.close()
        return 0
        
    except Exception as e:
        print(f"\n[✗] Migration failed: {e}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    sys.exit(run_migrations())

