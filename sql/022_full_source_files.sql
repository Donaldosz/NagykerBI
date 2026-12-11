-- 022_full_source_files.sql
-- Every file of a load_type full source is the complete state, so the loader records it as full
-- from now on (file_kind), like the _full_ file of a delta source: core can read "missing from a
-- full file = ended" the same way for both, and the full-file volume check covers them too.
-- Files of the one full source loaded before were recorded as scheduled.

update meta.source_file
set file_kind = 'full'
where source_id = 'cikkcsoportok' and file_kind = 'scheduled';
