# Folders and groups

These two pages are the long way to set up processing, one choice at a time. Starting from a folder on
[Workspace](open-data.md) does the same in one screen.

## Folders

1. **Experiment root**: the parent folder that holds your FLASH experiments (or **Browse**).
   Processing writes its results here.
2. **Choose experiments**: *Discover folders* checks every folder directly inside the root;
   *Name folders manually* lets you list experiment names and folders in a table.
3. **Folder checks** shows which folders are ready and why others are not. A ready folder holds a
   `Data Analysis` folder (or a `Results/Tables` layout).
4. **Processing options**: an optional analysis cache folder, the object threshold, and whether to
   import microscopy images.
5. **Use these folders** saves the choice and moves to Groups.

## Groups

1. **Design**: *Single factor* for one grouping (for example genotype), *Crossed (two factors)* for
   two groupings combined (for example genotype by treatment).
2. Fill the table with each group's short name (the letters in the animal names), full name and
   colour. Give the factor a **Factor name**.
3. **Comparison mode** says which groups to compare: every pair, each against a **Control group**,
   chosen **Pairs to compare**, or none.
4. For a crossed design you can **restrict comparisons within** one factor and **order groups by** one
   factor.
5. An optional **Explanation template** writes a sentence for each group; `<>` is replaced by its label.
6. **Preview** shows the groups exactly as processing will build them. **Save groups** checks them and
   moves to [Process](process.md).

Duplicate short names stop the preview: make every short name unique.
