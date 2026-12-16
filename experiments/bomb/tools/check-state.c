// SPDX-License-Identifier: GPL-2.0-only
/* Read only the development overlay metadata, without setting up a loop mount. */
#include <stdio.h>
#include <string.h>
#include <sys/types.h>
#include <ext2fs/ext2fs.h>

int main(void)
{
    ext2_filsys fs;
    ext2_ino_t ino;
    ext2_file_t marker;
    unsigned int length = 0;
    char buffer[32] = { 0 };
    const char *dirs[] = {"/upper/etc", "/upper/var", "/work", NULL};
    if (ext2fs_open("/data/denial-bomb/state.ext4", EXT2_FLAG_64BITS, 0, 0,
                    unix_io_manager, &fs))
        return 1;
    if (strncmp((char *)fs->super->s_volume_name, "BOMB_STATE", 16) ||
        fs->super->s_mnt_count < 2 || fs->super->s_state != EXT2_VALID_FS ||
        ext2fs_has_feature_journal_needs_recovery(fs->super))
        return 2;
    if (ext2fs_namei(fs, EXT2_ROOT_INO, EXT2_ROOT_INO, "/boot-tested", &ino) ||
        ext2fs_file_open(fs, ino, 0, &marker) ||
        ext2fs_file_read(marker, buffer, sizeof(buffer), &length) ||
        length != strlen("bomb-state-v1\n") || memcmp(buffer, "bomb-state-v1\n", length))
        return 3;
    ext2fs_file_close(marker);
    for (int i = 0; dirs[i]; ++i) {
        if (ext2fs_namei(fs, EXT2_ROOT_INO, EXT2_ROOT_INO, dirs[i], &ino) ||
            ext2fs_check_directory(fs, ino))
            return 4;
    }
    printf("PASS clean state, mounts=%u, marker, upper/etc, upper/var, work\n",
           fs->super->s_mnt_count);
    return ext2fs_close(fs) != 0;
}
