# Groundedness annotation

For each non-refused answer, mark every factual claim as supported (S) or not (N) by the cited passages.

## q01 (single_passage)
**Q:** What parameters does pathlib's Path.write_text accept, and when was newline added?

**Answer:** pathlib's Path.write_text accepts data, encoding, errors, and newline parameters. The newline parameter was added in version 3.10. [3] [1] [3] [1]

**Gold:** Path.write_text(data, encoding=None, errors=None, newline=None); the optional parameters mean the same as in open(), and the newline parameter was added in Python 3.10.

`pathlib-0066` Concrete paths > Reading and writing files > pathlib.Path.write_text #pathlib.Path.write_text

> [pathlib.rst | Concrete paths > Reading and writing files]
> pathlib.Path.write_text(data, encoding=None, errors=None, newline=None)
> Open the file pointed to in text mode, write data to it, and close the
> file::
> 
>    >>> p = Path('my_text_file')
>    >>> p.write_text('Text file contents')
>    18
>    >>> p.read_text()
>    'Text file contents'
> 
> An existing file of the same name is overwritten. The optional parameters
> have the same meaning as in open.
> 
> Added in version 3.5.
> 
> Changed in version 3.10:
>    The newline parameter was added.

`pathlib-0063` Concrete paths > Reading and writing files > pathlib.Path.open #pathlib.Path.open

> [pathlib.rst | Concrete paths > Reading and writing files]
> pathlib.Path.open(mode='r', buffering=-1, encoding=None, errors=None, newline=None)
> Open the file pointed to by the path, like the built-in open
> function does::
> 
>    >>> p = Path('setup.py')
>    >>> with p.open() as f:
>    ...     f.readline()
>    ...
>    '#!/usr/bin/env python3\n'

Claims: 
Verdict: 

## q02 (single_passage)
**Q:** What does PureWindowsPath('c:/Downloads/pathlib.tar.gz').with_stem('lib') return?

**Answer:** PureWindowsPath('c:/Downloads/lib.tar.gz') [1]

**Gold:** PureWindowsPath('c:/Downloads/lib.gz'); with_stem only replaces the stem, which is 'pathlib.tar'.

`pathlib-0035` Pure paths > Methods and properties > pathlib.PurePath.with_stem #pathlib.PurePath.with_stem

> [pathlib.rst | Pure paths > Methods and properties]
> pathlib.PurePath.with_stem(stem)
> Return a new path with the stem changed.  If the original path
> doesn't have a name, ValueError is raised::
> 
>    >>> p = PureWindowsPath('c:/Downloads/draft.txt')
>    >>> p.with_stem('final')
>    PureWindowsPath('c:/Downloads/final.txt')
>    >>> p = PureWindowsPath('c:/Downloads/pathlib.tar.gz')
>    >>> p.with_stem('lib')
>    PureWindowsPath('c:/Downloads/lib.gz')
>    >>> p = PureWindowsPath('c:/')
>    >>> p.with_stem('')
>    Traceback (most recent call last):
>      File "<stdin>", line 1, in <module>
>      File "/home/antoine/cpython/default/Lib/pathlib.py", line 861, in with_stem
>        return self.with_name(stem + self.suffix)
>      File "/home/antoine/cpython/default/Lib/pathlib.py", line 851, in with_name
>        raise ValueError("%r has an empty name" % (self,))
>    ValueError: PureWindowsPath('c:/') has an empty name
> 
> Added in version 3.9.

Claims: 
Verdict: 

## q04 (single_passage)
**Q:** What does os.path.splitroot return and which Python version added it?

**Answer:** os.path.splitroot returns a 3-item tuple `(drive, root, tail)` where `drive` is a device name or mount point, `root` is a string of separators after the drive, and `tail` is everything after the root. It was added in version 3.12. [1]

**Gold:** A 3-tuple (drive, root, tail) where drive + root + tail == path; it was added in Python 3.12.

`os.path-0032` (top) > os.path.splitroot #os.path.splitroot

> [os.path.rst | Introduction]
> os.path.splitroot(path)
> Split the pathname path into a 3-item tuple `(drive, root, tail)` where
> drive is a device name or mount point, root is a string of separators
> after the drive, and tail is everything after the root. Any of these
> items may be the empty string. In all cases, `drive + root + tail` will
> be the same as path.
> 
> On POSIX systems, drive is always empty. The root may be empty (if path is
> relative), a single forward slash (if path is absolute), or two forward slashes
> (implementation-defined per `IEEE Std 1003.1-2017; 4.13 Pathname Resolution
> <https://pubs.opengroup.org/onlinepubs/9699919799/basedefs/V1_chap04.html#tag_04_13>`_.)
> For example::
> 
>    >>> splitroot('/home/sam')
>    ('', '/', 'home/sam')
>    >>> splitroot('//home/sam')
>    ('', '//', 'home/sam')
>    >>> splitroot('///home/sam')
>    ('', '/', '//home/sam')
> 
> On Windows, drive may be empty, a drive-letter name, a UNC share, or a device
> name. The root may be empty, a forward slash, or a backward slash. For
> example::
> 
>    >>> splitroot('C:/Users/Sam')
>    ('C:', '/', 'Users/Sam')
>    >>> splitroot('//Server/Share/Users/Sam')
>    ('//Server/Share', '/', 'Users/Sam')
> 
> Added in version 3.12.

Claims: 
Verdict: 

## q06 (single_passage)
**Q:** Which attributes does a timedelta store internally if I pass it hours and weeks?

**Answer:** [1] [2] [3]
Timedelta internally stores days, seconds, and microseconds. The hours and weeks are converted to days, and the process of normalization ensures that only days, seconds, and microseconds are stored.

**Gold:** Only days, seconds and microseconds are stored; an hour becomes 3600 seconds and a week becomes 7 days.

`datetime-0017` timedelta Objects > datetime.timedelta #datetime.timedelta

> [datetime.rst | timedelta Objects]
> datetime.timedelta(days=0, seconds=0, microseconds=0, milliseconds=0, minutes=0, hours=0, weeks=0)
> All arguments are optional and default to 0. Arguments may be integers
> or floats, and may be positive or negative.
> 
> Only days, seconds and microseconds are stored internally.
> Arguments are converted to those units:
> 
> * A millisecond is converted to 1000 microseconds.
> * A minute is converted to 60 seconds.
> * An hour is converted to 3600 seconds.
> * A week is converted to 7 days.
> 
> and days, seconds and microseconds are then normalized so that the
> representation is unique, with
> 
> * `0 <= microseconds < 1000000`
> * `0 <= seconds < 360024` (the number of seconds in one day)
>  `-999999999 <= days <= 999999999`
> 
> The following example illustrates how any arguments besides
> days, seconds and microseconds are "merged" and normalized into those
> three resulting attributes::
> 
>     >>> from datetime import timedelta
>     >>> delta = timedelta(
>     ...     days=50,
>     ...     seconds=27,
>     ...     microseconds=10,
>     ...     milliseconds=29000,
>     ...     minutes=5,
>     ...     hours=8,
>     ...     weeks=2
>     ... )
>     >>> # Only days, seconds, and microseconds remain
>     >>> delta
>     datetime.timedelta(days=64, seconds=29156, microseconds=10)

`datetime-0018` timedelta Objects > datetime.timedelta #datetime.timedelta

> [datetime.rst | timedelta Objects]
> datetime.timedelta(days=0, seconds=0, microseconds=0, milliseconds=0, minutes=0, hours=0, weeks=0)
> If any argument is a float and there are fractional microseconds,
> the fractional microseconds left over from all arguments are
> combined and their sum is rounded to the nearest microsecond using
> round-half-to-even tiebreaker. If no argument is a float, the
> conversion and normalization processes are exact (no information is
> lost).
> 
> If the normalized value of days lies outside the indicated range,
> OverflowError is raised.
> 
> Note that normalization of negative values may be surprising at first. For
> example::
> 
>    >>> from datetime import timedelta
>    >>> d = timedelta(microseconds=-1)
>    >>> (d.days, d.seconds, d.microseconds)
>    (-1, 86399, 999999)

`datetime-0023` timedelta Objects #datetime-timedelta

> [datetime.rst | timedelta Objects]
> Note that, because of normalization, `timedelta.max` is greater than `-timedelta.min`.
> `-timedelta.max` is not representable as a timedelta object.
> 
> Instance attributes (read-only):

Claims: 
Verdict: 

## q08 (single_passage)
**Q:** What does Path.is_junction() check and on which platforms does it matter?

**Answer:** Path.is_junction() checks if a path points to a junction, a type of symbolic link specific to Windows. [1]

**Gold:** It returns True if the path points to a junction and False otherwise; currently only Windows supports junctions. Added in 3.12.

`pathlib-0056` Concrete paths > Querying file type and status > pathlib.Path.is_junction #pathlib.Path.is_junction

> [pathlib.rst | Concrete paths > Querying file type and status]
> pathlib.Path.is_junction()
> Return `True` if the path points to a junction, and `False` for any other
> type of file. Currently only Windows supports junctions.
> 
> Added in version 3.12.

Claims: 
Verdict: 

## q09 (single_passage)
**Q:** What happens if I call time.sleep(0) on Windows?

**Answer:** [3] [2]
Calling time.sleep(0) on Windows causes the thread to relinquish the remainder of its time slice to any other thread that is ready to run. If there are no other threads ready to run, the function returns immediately, and the thread continues execution.

**Gold:** The thread gives up the rest of its time slice to any other ready thread; if none is ready the function returns immediately. Sleep(0) is used.

`time-0022` Functions > time.sleep #time.sleep

> [time.rst | Functions]
> time.sleep(secs)
> Suspend execution of the calling thread for the given number of seconds.
> The argument may be a floating-point number to indicate a more precise sleep
> time.
> 
> If the sleep is interrupted by a signal and no exception is raised by the
> signal handler, the sleep is restarted with a recomputed timeout.
> 
> The suspension time may be longer than requested by an arbitrary amount,
> because of the scheduling of other activity in the system.
> 
> On Windows, if secs is zero, the thread relinquishes the remainder of its
> time slice to any other thread that is ready to run. If there are no other
> threads ready to run, the function returns immediately, and the thread
> continues execution.  On Windows 8.1 and newer the implementation uses
> a `high-resolution timer
> <https://docs.microsoft.com/en-us/windows-hardware/drivers/kernel/high-resolution-timers>`_
> which provides resolution of 100 nanoseconds. If secs is zero, `Sleep(0)` is used.
> 
> Unix implementation:
> 
> * Use `clock_nanosleep()` if available (resolution: 1 nanosecond);
> * Or use `nanosleep()` if available (resolution: 1 nanosecond);
> * Or use `select()` (resolution: 1 microsecond).

`time-0002` (top) #time-time-access-and-conversions

> [time.rst | Introduction]
> * On the other hand, the precision of time and sleep is better
>   than their Unix equivalents: times are expressed as floating-point numbers,
>   time returns the most accurate time available (using Unix
>   gettimeofday where available), and sleep will accept a time
>   with a nonzero fraction (Unix select is used to implement this, where
>   available).
> 
> * The time value as returned by gmtime, localtime, and
>   strptime, and accepted by asctime, mktime and
>   strftime, is a sequence of 9 integers.  The return values of
>   gmtime, localtime, and strptime also offer attribute
>   names for individual fields.
> 
>   See struct_time for a description of these objects.
> 
>   Changed in version 3.3:
>      The struct_time type was extended to provide
>      the struct_time.tm_gmtoff and struct_time.tm_zone
>      attributes when platform supports corresponding
>      `struct tm` members.
> 
>   Changed in version 3.6:
>      The struct_time attributes
>      struct_time.tm_gmtoff and struct_time.tm_zone
>      are now available on all platforms.
> 
> * Use the following functions to convert between time representations:

Claims: 
Verdict: 

## q10 (table_lookup)
**Q:** Which strftime directive gives the day of the year, and how is it formatted?

**Answer:** [1] [2] The `%j` directive gives the day of the year, formatted as a zero-padded decimal number. [1] [2]

**Gold:** %j: day of the year as a zero-padded decimal number, 001 to 366.

`time-0026` Functions > time.strftime #time.strftime

> [time.rst | Functions]
> time.strftime(format[, t])
> Table columns: Directive | Meaning | Notes
> Directive: `%I`; Meaning: Hour (12-hour clock) as a decimal number [01,12].
> Directive: `%j`; Meaning: Day of the year as a decimal number [001,366].
> Directive: `%m`; Meaning: Month as a decimal number [01,12].
> Directive: `%M`; Meaning: Minute as a decimal number [00,59].
> Directive: `%p`; Meaning: Locale's equivalent of either AM or PM.; Notes: (2)
> Directive: `%S`; Meaning: Second as a decimal number [00,61].; Notes: (3)
> Directive: `%U`; Meaning: Week number of the year (Sunday as the first day of the week) as a decimal number [00,53]. All days in a new year preceding the first Sunday are considered to be in week 0.; Notes: (4)
> Directive: `%w`; Meaning: Weekday as a decimal number [0(Sunday),6].

`datetime-0183` datetime.strftime and datetime.strptime Behavior > datetime.strftime and datetime.strptime Format Codes #datetime-strftime-and-datetime-strptime-format-codes

> [datetime.rst | datetime.strftime and datetime.strptime Behavior > datetime.strftime and datetime.strptime Format Codes]
> Table columns: Directive | Meaning | Example | Notes
> Directive: `%Z`; Meaning: Time zone name (empty string if the object is naive).; Example: (empty), UTC, GMT; Notes: (6)
> Directive: `%j`; Meaning: Day of the year as a zero-padded decimal number.; Example: 001, 002, ..., 366; Notes: (9)
> Directive: `%U`; Meaning: Week number of the year (Sunday as the first day of the week) as a zero-padded decimal number. All days in a new year preceding the first Sunday are considered to be in week 0.; Example: 00, 01, ..., 53; Notes: (7), (9)
> Directive: `%W`; Meaning: Week number of the year (Monday as the first day of the week) as a zero-padded decimal number. All days in a new year preceding the first Monday are considered to be in week 0.; Example: 00, 01, ..., 53; Notes: (7), (9)
> Directive: `%c`; Meaning: Locale's appropriate date and time representation.; Example: Tue Aug 16 21:30:00 1988 (en_US); Di 16 Aug 21:30:00 1988 (de_DE); Notes: (1)
> Directive: `%x`; Meaning: Locale's appropriate date representation.; Example: 08/16/88 (None); 08/16/1988 (en_US); 16.08.1988 (de_DE); Notes: (1)
> Directive: `%X`; Meaning: Locale's appropriate time representation.; Example: 21:30:00 (en_US); 21:30:00 (de_DE); Notes: (1)
> Directive: `%%`; Meaning: A literal `'%'` character.; Example: %

Claims: 
Verdict: 

## q11 (table_lookup)
**Q:** What is the pathlib equivalent of os.path.realpath?

**Answer:** The pathlib equivalent of os.path.realpath is Path.resolve [2]_.

**Gold:** Path.resolve().

`pathlib-0005` Pure paths > pathlib.PurePath #pathlib.PurePath

> [pathlib.rst | Pure paths]
> pathlib.PurePath(*pathsegments)
> Spurious slashes and single dots are collapsed, but double dots (`'..'`)
> and leading double slashes (`'//'`) are not, since this would change the
> meaning of a path for various reasons (e.g. symbolic links, UNC paths)::
> 
>    >>> PurePath('foo//bar')
>    PurePosixPath('foo/bar')
>    >>> PurePath('//foo/bar')
>    PurePosixPath('//foo/bar')
>    >>> PurePath('foo/./bar')
>    PurePosixPath('foo/bar')
>    >>> PurePath('foo/../bar')
>    PurePosixPath('foo/../bar')
> 
> (a naïve approach would make `PurePosixPath('foo/../bar')` equivalent
> to `PurePosixPath('bar')`, which is wrong if `foo` is a symbolic link
> to another directory)
> 
> Pure path objects implement the os.PathLike interface, allowing them
> to be used anywhere the interface is accepted.
> 
> Changed in version 3.6:
>    Added support for the os.PathLike interface.

Claims: 
Verdict: 

## q15 (multi_document)
**Q:** How do os.path.exists and Path.exists treat a broken symbolic link, and how can I check that the link itself exists?

**Answer:** [1] [2] os.path.exists returns `False` for broken symbolic links, while Path.exists follows symlinks by default and returns `True` for them. To check if a symlink exists, you can use Path.exists with the argument `follow_symlinks=False`. [2] [3]

**Gold:** os.path.exists returns False for broken symlinks (os.path.lexists returns True for them). Path.exists follows symlinks too; since 3.12 Path.exists(follow_symlinks=False) checks the link itself.

`os.path-0007` (top) > os.path.exists #os.path.exists

> [os.path.rst | Introduction]
> os.path.exists(path)
> Return `True` if path refers to an existing path or an open
> file descriptor.  Returns `False` for broken symbolic links.  On
> some platforms, this function may return `False` if permission is
> not granted to execute os.stat on the requested file, even
> if the path physically exists.
> 
> Changed in version 3.3:
>    path can now be an integer: `True` is returned if it is an
>     open file descriptor, `False` otherwise.
> 
> Changed in version 3.6:
>    Accepts a path-like object.

`pathlib-0052` Concrete paths > Querying file type and status > pathlib.Path.exists #pathlib.Path.exists

> [pathlib.rst | Concrete paths > Querying file type and status]
> pathlib.Path.exists(*, follow_symlinks=True)
> Return `True` if the path points to an existing file or directory.
> 
> This method normally follows symlinks; to check if a symlink exists, add
> the argument `follow_symlinks=False`.
> 
> ::
> 
>    >>> Path('.').exists()
>    True
>    >>> Path('setup.py').exists()
>    True
>    >>> Path('/etc').exists()
>    True
>    >>> Path('nonexistentfile').exists()
>    False
> 
> Changed in version 3.12:
>    The follow_symlinks parameter was added.

`os.path-0008` (top) > os.path.lexists #os.path.lexists

> [os.path.rst | Introduction]
> os.path.lexists(path)
> Return `True` if path refers to an existing path, including
> broken symbolic links.   Equivalent to exists on platforms lacking
> os.lstat.
> 
> Changed in version 3.6:
>    Accepts a path-like object.

Claims: 
Verdict: 
