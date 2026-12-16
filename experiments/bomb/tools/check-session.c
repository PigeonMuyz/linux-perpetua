// SPDX-License-Identifier: MIT
// Execute only the offline session checks. Private mounts die with the process.
#define _GNU_SOURCE
#include <sched.h>
#include <sys/mount.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
static void must(int rc,const char *label){ if(rc<0){perror(label);exit(1);} }
int main(void){
  must(unshare(CLONE_NEWNS),"unshare");
  must(mount(NULL,"/",NULL,MS_PRIVATE|MS_REC,NULL),"private");
  const char *src[]={"/dev/dri","/sys","/proc",NULL};
  for(int i=0;src[i];i++){
    const char *dst=src[i]+1;
    must(mount(src[i],dst,NULL,MS_BIND,NULL),src[i]);
    must(mount(NULL,dst,NULL,MS_REMOUNT|MS_BIND|MS_RDONLY,NULL),dst);
  }
  must(mount("/dev/null","dev/null",NULL,MS_BIND,NULL),"null");
  must(chroot("."),"chroot"); must(chdir("/"),"cd");
  char *e[]={"HOME=/root","PATH=/usr/bin","LANG=C","DENIAL_SHELL_PROFILE=mobile",NULL};
  char *a[]={"/usr/bin/bash","-ec","deniald --version; exec denial-session --check",NULL};
  must(execve(a[0],a,e),"exec");
  return 1;
}
