"""Lists whose letter keys belong to Sona Studio.

Linda (and NVDA on Windows) search a list by first letter: in a GTK 3 list
box, Linda takes every letter typed on its items for itself, to move to the
item the letter begins (NVDAObjects/AtSpi/typeAhead.py in Linda, for items
whose AT-SPI role is "list item" inside a "list box"). Sona Studio's lists
have keys of their own on letters (L loops, M mutes, C copies ...), which
then never arrived. A list box given the plain role "list" is read the same
and leaves the letters to the program.
"""


def own_letter_keys(listbox):
    """Makes a Gtk.ListBox leave its letter keys to the program."""
    import gi
    gi.require_version("Atk", "1.0")
    from gi.repository import Atk
    listbox.get_accessible().set_role(Atk.Role.LIST)
    return listbox
