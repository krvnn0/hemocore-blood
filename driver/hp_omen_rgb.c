// SPDX-License-Identifier: GPL-2.0
/*
 * hp_omen_rgb - HP OMEN 4-zone keyboard lighting via HP WMI BIOS interface.
 * Coexists with the stock hp_wmi driver (fans, platform profile stay there).
 */
#include <linux/module.h>
#include <linux/platform_device.h>
#include <linux/acpi.h>
#include <linux/mutex.h>
#include <linux/slab.h>
#include <linux/string.h>
#include <linux/kernel.h>

#define HP_BIOS_GUID   "5FB7F034-2C63-45e9-BE91-3D44E2C707E4"
#define HP_SIGNATURE   0x55434553
#define HP_FOURZONE    0x20009
#define FZ_SUPPORTED   1
#define FZ_COLOR_GET   2
#define FZ_COLOR_SET   3
#define FZ_STATE_GET   4
#define FZ_STATE_SET   5
#define FZ_COLOR_OFF   25
#define FZ_BUF         128
#define FZ_MID         2 /* 128 byte output */

struct bios_args {
	u32 signature;
	u32 command;
	u32 commandtype;
	u32 datasize;
	u8 data[FZ_BUF];
};

struct bios_return {
	u32 sigpass;
	u32 return_code;
};

static DEFINE_MUTEX(fz_lock);
static struct platform_device *pdev;

static int fz_query(u32 type, u8 *buf /* FZ_BUF in/out */)
{
	struct bios_args args = {
		.signature = HP_SIGNATURE,
		.command = HP_FOURZONE,
		.commandtype = type,
		.datasize = FZ_BUF,
	};
	struct acpi_buffer in = { sizeof(args), &args };
	struct acpi_buffer out = { ACPI_ALLOCATE_BUFFER, NULL };
	union acpi_object *obj;
	acpi_status st;
	int ret = 0;

	memcpy(args.data, buf, FZ_BUF);
	st = wmi_evaluate_method(HP_BIOS_GUID, 0, (type == FZ_COLOR_GET || type == FZ_COLOR_SET) ? 3 : FZ_MID, &in, &out);
	if (ACPI_FAILURE(st))
		return -EIO;
	obj = out.pointer;
	if (!obj)
		return -EINVAL;
	if (obj->type != ACPI_TYPE_BUFFER ||
	    obj->buffer.length < sizeof(struct bios_return)) {
		ret = -EINVAL;
		goto out;
	}
	{
		struct bios_return *r = (struct bios_return *)obj->buffer.pointer;

		if (r->return_code) {
			ret = -EIO;
			goto out;
		}
		if (obj->buffer.length > sizeof(*r))
			memcpy(buf, obj->buffer.pointer + sizeof(*r),
			       min_t(size_t, FZ_BUF, obj->buffer.length - sizeof(*r)));
	}
out:
	kfree(out.pointer);
	return ret;
}

static ssize_t supported_show(struct device *d, struct device_attribute *a, char *b)
{
	u8 buf[FZ_BUF] = {0};
	int r;

	mutex_lock(&fz_lock);
	r = fz_query(FZ_SUPPORTED, buf);
	mutex_unlock(&fz_lock);
	return sysfs_emit(b, "%d\n", r == 0);
}

static ssize_t state_show(struct device *d, struct device_attribute *a, char *b)
{
	u8 buf[FZ_BUF] = {0};
	int r;

	mutex_lock(&fz_lock);
	r = fz_query(FZ_STATE_GET, buf);
	mutex_unlock(&fz_lock);
	if (r)
		return r;
	return sysfs_emit(b, "%d\n", buf[0] == 0xe4);
}

static ssize_t state_store(struct device *d, struct device_attribute *a,
			   const char *b, size_t n)
{
	u8 buf[FZ_BUF] = {0};
	bool on;
	int r;

	if (kstrtobool(b, &on))
		return -EINVAL;
	buf[0] = on ? 0xe4 : 0x64;
	mutex_lock(&fz_lock);
	r = fz_query(FZ_STATE_SET, buf);
	mutex_unlock(&fz_lock);
	return r ? r : n;
}

static int get_colors(u8 *buf)
{
	memset(buf, 0, FZ_BUF);
	return fz_query(FZ_COLOR_GET, buf);
}

static ssize_t zones_show(struct device *d, struct device_attribute *a, char *b)
{
	u8 buf[FZ_BUF];
	int r, i, len = 0;

	mutex_lock(&fz_lock);
	r = get_colors(buf);
	mutex_unlock(&fz_lock);
	if (r)
		return r;
	for (i = 0; i < 4; i++)
		len += sysfs_emit_at(b, len, "%02x%02x%02x%s", buf[FZ_COLOR_OFF + i * 3],
				     buf[FZ_COLOR_OFF + i * 3 + 1],
				     buf[FZ_COLOR_OFF + i * 3 + 2], i < 3 ? " " : "\n");
	return len;
}

static int parse_hex(const char *s, u8 *rgb)
{
	int i;

	for (i = 0; i < 6; i++)
		if (!isxdigit(s[i]))
			return -EINVAL;
	for (i = 0; i < 3; i++) {
		char t[3] = { s[i * 2], s[i * 2 + 1], 0 };
		unsigned int v;

		if (kstrtouint(t, 16, &v))
			return -EINVAL;
		rgb[i] = v;
	}
	return 0;
}

/* Accepts "RRGGBB RRGGBB RRGGBB RRGGBB" */
static ssize_t zones_store(struct device *d, struct device_attribute *a,
			   const char *b, size_t n)
{
	u8 buf[FZ_BUF], c[4][3];
	const char *p = b;
	int i, r;

	for (i = 0; i < 4; i++) {
		while (*p == ' ' || *p == '\t')
			p++;
		if (strnlen(p, 6) < 6 || parse_hex(p, c[i]))
			return -EINVAL;
		p += 6;
	}
	mutex_lock(&fz_lock);
	r = get_colors(buf);
	if (!r) {
		memcpy(buf + FZ_COLOR_OFF, c, 12);
		r = fz_query(FZ_COLOR_SET, buf);
	}
	mutex_unlock(&fz_lock);
	return r ? r : n;
}

static ssize_t zone_show(struct device *d, struct device_attribute *a, char *b);
static ssize_t zone_store(struct device *d, struct device_attribute *a,
			  const char *b, size_t n);

static DEVICE_ATTR_RO(supported);
static DEVICE_ATTR_RW(state);
static DEVICE_ATTR(zones_all, 0664, zones_show, zones_store);
static DEVICE_ATTR(zone0, 0664, zone_show, zone_store);
static DEVICE_ATTR(zone1, 0664, zone_show, zone_store);
static DEVICE_ATTR(zone2, 0664, zone_show, zone_store);
static DEVICE_ATTR(zone3, 0664, zone_show, zone_store);

static int fz_zone_idx(struct device_attribute *a)
{
	if (a == &dev_attr_zone0) return 0;
	if (a == &dev_attr_zone1) return 1;
	if (a == &dev_attr_zone2) return 2;
	return 3;
}

static ssize_t zone_show(struct device *d, struct device_attribute *a, char *b)
{
	u8 buf[FZ_BUF];
	int r, o = FZ_COLOR_OFF + fz_zone_idx(a) * 3;

	mutex_lock(&fz_lock);
	r = get_colors(buf);
	mutex_unlock(&fz_lock);
	if (r)
		return r;
	return sysfs_emit(b, "%02x%02x%02x\n", buf[o], buf[o + 1], buf[o + 2]);
}

static ssize_t zone_store(struct device *d, struct device_attribute *a,
			  const char *b, size_t n)
{
	u8 buf[FZ_BUF], c[3];
	int r, o = FZ_COLOR_OFF + fz_zone_idx(a) * 3;

	if (n < 6 || parse_hex(b, c))
		return -EINVAL;
	mutex_lock(&fz_lock);
	r = get_colors(buf);
	if (!r) {
		memcpy(buf + o, c, 3);
		r = fz_query(FZ_COLOR_SET, buf);
	}
	mutex_unlock(&fz_lock);
	return r ? r : n;
}

static struct attribute *fz_attrs[] = {
	&dev_attr_supported.attr, &dev_attr_state.attr, &dev_attr_zones_all.attr,
	&dev_attr_zone0.attr, &dev_attr_zone1.attr, &dev_attr_zone2.attr,
	&dev_attr_zone3.attr, NULL,
};
ATTRIBUTE_GROUPS(fz);

static int fz_probe(struct platform_device *p)
{
	u8 buf[FZ_BUF] = {0};
	int r;

	mutex_lock(&fz_lock);
	r = fz_query(FZ_SUPPORTED, buf);
	mutex_unlock(&fz_lock);
	if (r) {
		dev_err(&p->dev, "4-zone lighting not supported by firmware (%d)\n", r);
		return -ENODEV;
	}
	return 0;
}

static void fz_remove(struct platform_device *p) { }

static struct platform_driver fz_driver = {
	.driver = { .name = "hp_omen_rgb", .dev_groups = fz_groups },
	.probe = fz_probe,
	.remove = fz_remove,
};

static int __init fz_init(void)
{
	int r;

	if (!wmi_has_guid(HP_BIOS_GUID))
		return -ENODEV;
	r = platform_driver_register(&fz_driver);
	if (r)
		return r;
	pdev = platform_device_register_simple("hp_omen_rgb", -1, NULL, 0);
	if (IS_ERR(pdev)) {
		platform_driver_unregister(&fz_driver);
		return PTR_ERR(pdev);
	}
	if (!pdev->dev.driver) { /* probe failed */
		platform_device_unregister(pdev);
		platform_driver_unregister(&fz_driver);
		return -ENODEV;
	}
	return 0;
}

static void __exit fz_exit(void)
{
	platform_device_unregister(pdev);
	platform_driver_unregister(&fz_driver);
}

module_init(fz_init);
module_exit(fz_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("HP OMEN 4-zone keyboard lighting");
MODULE_ALIAS("wmi:5FB7F034-2C63-45E9-BE91-3D44E2C707E4");
